from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional
from uuid import UUID
from datetime import date, timedelta

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.inventario import Categoria, Producto, MovimientoKardex, TipoKardex
from app.models.proveedor import Proveedor
from app.schemas.inventario import (
    CategoriaCreate, CategoriaUpdate, CategoriaResponse,
    ProductoCreate, ProductoUpdate, ProductoResponse,
    AjusteStockRequest, KardexResponse, AlertaResponse,
)
from app.api.v1.deps import get_current_usuario
from app.services.inventario_excel_service import (
    generar_plantilla_excel, importar_productos_excel,
)
from app.services.realtime_service import notificar_negocio

router = APIRouter(prefix="/inventario", tags=["Inventario"])


async def _validar_referencias(db: AsyncSession, negocio_id: UUID, categoria_id, proveedor_id) -> None:
    """[v2.1] La categoría y el proveedor de un producto deben ser DEL MISMO negocio.

    [APRENDE] Sin esta validación, la Bodega A podía crear un producto con el
    categoria_id/proveedor_id de la Bodega B (la FK solo exige que el id exista,
    no que sea del mismo negocio). Lo detectó tests/test_aislamiento_v2.py.
    """
    for modelo, valor, nombre in ((Categoria, categoria_id, "Categoría"), (Proveedor, proveedor_id, "Proveedor")):
        if valor is None:
            continue
        existe = await db.scalar(select(modelo.id).where(modelo.id == valor, modelo.negocio_id == negocio_id))
        if not existe:
            raise HTTPException(404, f"{nombre} no encontrado")


def _producto_to_response(p: Producto) -> ProductoResponse:
    hoy = date.today()
    alerta_stock = p.stock_actual <= p.stock_minimo and p.stock_minimo > 0
    alerta_venc = False
    if p.fecha_vencimiento:
        alerta_venc = p.fecha_vencimiento <= hoy + timedelta(days=p.dias_alerta_vencimiento)
    return ProductoResponse(
        id=p.id,
        codigo=p.codigo,
        nombre=p.nombre,
        descripcion=p.descripcion,
        categoria_id=p.categoria_id,
        proveedor_id=p.proveedor_id,
        unidad_venta=p.unidad_venta.value,
        unidad_compra=p.unidad_compra.value,
        factor_conversion=p.factor_conversion,
        precio_venta=float(p.precio_venta),
        costo_promedio=float(p.costo_promedio),
        stock_actual=p.stock_actual,
        stock_minimo=p.stock_minimo,
        fecha_vencimiento=p.fecha_vencimiento,
        dias_alerta_vencimiento=p.dias_alerta_vencimiento,
        afectacion_igv=p.afectacion_igv.value,
        activo=p.activo,
        alerta_stock=alerta_stock,
        alerta_vencimiento=alerta_venc,
    )


# ── Categorías ────────────────────────────────────────────────────────────────

@router.get("/categorias", response_model=list[CategoriaResponse])
async def listar_categorias(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Categoria)
        .where(Categoria.negocio_id == current_user.negocio_id, Categoria.activo == True)
        .order_by(Categoria.nombre)
    )
    return result.scalars().all()


@router.post("/categorias", response_model=CategoriaResponse, status_code=201)
async def crear_categoria(
    data: CategoriaCreate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    cat = Categoria(negocio_id=current_user.negocio_id, **data.model_dump())
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return cat


@router.patch("/categorias/{cat_id}", response_model=CategoriaResponse)
async def actualizar_categoria(
    cat_id: UUID,
    data: CategoriaUpdate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Categoria).where(Categoria.id == cat_id, Categoria.negocio_id == current_user.negocio_id)
    )
    cat = result.scalar_one_or_none()
    if not cat:
        raise HTTPException(404, "Categoría no encontrada")
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(cat, field, value)
    await db.commit()
    await db.refresh(cat)
    return cat


# ── Productos ─────────────────────────────────────────────────────────────────

@router.get("/productos", response_model=list[ProductoResponse])
async def listar_productos(
    q: Optional[str] = Query(None),
    categoria_id: Optional[UUID] = Query(None),
    solo_alertas: bool = Query(False),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    query = select(Producto).where(
        Producto.negocio_id == current_user.negocio_id,
        Producto.activo == True,
    )
    if q:
        query = query.where(Producto.nombre.ilike(f"%{q}%"))
    if categoria_id:
        query = query.where(Producto.categoria_id == categoria_id)
    query = query.order_by(Producto.nombre)
    result = await db.execute(query)
    productos = result.scalars().all()

    responses = [_producto_to_response(p) for p in productos]

    if solo_alertas:
        responses = [r for r in responses if r.alerta_stock or r.alerta_vencimiento]

    return responses


@router.post("/productos", response_model=ProductoResponse, status_code=201)
async def crear_producto(
    data: ProductoCreate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    await _validar_referencias(db, current_user.negocio_id, data.categoria_id, data.proveedor_id)
    producto = Producto(
        negocio_id=current_user.negocio_id,
        **data.model_dump(),
    )
    db.add(producto)
    # IMPORTANTE: sin este flush, producto.id sigue siendo None (el UUID lo
    # genera SQLAlchemy recién al hacer flush/commit) y el kardex de abajo se
    # guardaría con producto_id=NULL, lo que viola la FK NOT NULL y hace
    # fallar TODO el registro cuando se ingresa un producto con stock inicial.
    await db.flush()

    # Kardex inicial si viene con stock
    if data.stock_actual > 0:
        kardex = MovimientoKardex(
            negocio_id=current_user.negocio_id,
            producto_id=producto.id,
            usuario_id=current_user.id,
            tipo=TipoKardex.AJUSTE_POSITIVO,
            cantidad=data.stock_actual,
            costo_unitario=data.costo_promedio,
            saldo_resultante=data.stock_actual,
            descripcion="Stock inicial",
            referencia_tipo="AJUSTE",
        )
        db.add(kardex)

    await db.commit()
    await db.refresh(producto)
    return _producto_to_response(producto)


@router.get("/productos/plantilla-excel")
async def descargar_plantilla_productos(
    current_user: Usuario = Depends(get_current_usuario),
):
    """
    Plantilla .xlsx con TODOS los campos de un producto (los necesarios para
    poder venderlo, no solo los básicos) — código/SKU queda opcional a
    propósito, porque muchos productos (a granel, fruta suelta) no tienen
    código de barras pero sí el resto de los datos.
    """
    contenido = generar_plantilla_excel()
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=plantilla_productos_caseritoai.xlsx"},
    )


@router.post("/productos/importar-excel")
async def importar_productos_excel_endpoint(
    archivo: UploadFile = File(...),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Carga masiva desde el Excel de la plantilla. Resiliente a propósito:
    una fila con error (dato faltante o inválido) NO detiene el resto — se
    reporta en "errores" con el número de fila, y las filas válidas igual
    se crean. Así el negocio no tiene que corregir y resubir todo el
    archivo por un solo error de tipeo en una fila.
    """
    if not archivo.filename or not archivo.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(400, "Sube un archivo .xlsx (usa la plantilla descargada desde la app)")

    contenido = await archivo.read()
    resultado = await importar_productos_excel(
        contenido, current_user.negocio_id, current_user.id, db
    )
    if resultado["creados"] > 0:
        await notificar_negocio(current_user.negocio_id, "productos_importados")
    return resultado


@router.get("/productos/{producto_id}", response_model=ProductoResponse)
async def obtener_producto(
    producto_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Producto).where(
            Producto.id == producto_id,
            Producto.negocio_id == current_user.negocio_id,
        )
    )
    p = result.scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Producto no encontrado")
    return _producto_to_response(p)


@router.patch("/productos/{producto_id}", response_model=ProductoResponse)
async def actualizar_producto(
    producto_id: UUID,
    data: ProductoUpdate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Producto).where(
            Producto.id == producto_id,
            Producto.negocio_id == current_user.negocio_id,
        )
    )
    p = result.scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Producto no encontrado")
    cambios = data.model_dump(exclude_none=True)
    await _validar_referencias(db, current_user.negocio_id, cambios.get("categoria_id"), cambios.get("proveedor_id"))
    for field, value in cambios.items():
        setattr(p, field, value)
    await db.commit()
    await db.refresh(p)
    return _producto_to_response(p)


@router.delete("/productos/{producto_id}", status_code=204)
async def eliminar_producto(
    producto_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Producto).where(
            Producto.id == producto_id,
            Producto.negocio_id == current_user.negocio_id,
        )
    )
    p = result.scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Producto no encontrado")
    p.activo = False
    await db.commit()


@router.post("/productos/{producto_id}/ajuste", response_model=ProductoResponse)
async def ajustar_stock(
    producto_id: UUID,
    data: AjusteStockRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Ajuste manual de stock (positivo o negativo)."""
    result = await db.execute(
        select(Producto).where(
            Producto.id == producto_id,
            Producto.negocio_id == current_user.negocio_id,
        )
    )
    p = result.scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Producto no encontrado")

    nuevo_stock = p.stock_actual + data.cantidad
    if nuevo_stock < 0:
        raise HTTPException(400, f"Stock insuficiente. Stock actual: {p.stock_actual}")

    tipo = TipoKardex.AJUSTE_POSITIVO if data.cantidad > 0 else TipoKardex.AJUSTE_NEGATIVO

    kardex = MovimientoKardex(
        negocio_id=current_user.negocio_id,
        producto_id=p.id,
        usuario_id=current_user.id,
        tipo=tipo,
        cantidad=abs(data.cantidad),
        costo_unitario=float(p.costo_promedio),
        saldo_resultante=nuevo_stock,
        descripcion=data.descripcion or "Ajuste manual",
        referencia_tipo="AJUSTE",
    )
    db.add(kardex)
    p.stock_actual = nuevo_stock
    await db.commit()
    await db.refresh(p)
    return _producto_to_response(p)


@router.get("/productos/{producto_id}/kardex", response_model=list[KardexResponse])
async def kardex_producto(
    producto_id: UUID,
    proveedor_id: Optional[UUID] = Query(None),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    # [v2.2] Cada entrada por compra trae su proveedor y su comprobante; se puede filtrar por proveedor.
    from app.models.proveedor import MovimientoProveedor, Proveedor
    from app.services.compras_service import texto_comprobante
    q = (select(MovimientoKardex, Proveedor.nombre, MovimientoProveedor)
         .outerjoin(Proveedor, Proveedor.id == MovimientoKardex.proveedor_id)
         .outerjoin(MovimientoProveedor, MovimientoProveedor.id == MovimientoKardex.compra_id)
         .where(MovimientoKardex.producto_id == producto_id, MovimientoKardex.negocio_id == current_user.negocio_id))
    if proveedor_id:
        q = q.where(MovimientoKardex.proveedor_id == proveedor_id)
    filas = (await db.execute(q.order_by(MovimientoKardex.created_at.desc()).limit(200))).all()
    return [KardexResponse(
        id=k.id, tipo=k.tipo, cantidad=k.cantidad, costo_unitario=float(k.costo_unitario or 0),
        precio_unitario=float(k.precio_unitario or 0), saldo_resultante=k.saldo_resultante,
        referencia_tipo=k.referencia_tipo, descripcion=k.descripcion, created_at=k.created_at,
        proveedor_id=k.proveedor_id, proveedor_nombre=nombre, compra_id=k.compra_id,
        comprobante=texto_comprobante(c) if c is not None else None) for k, nombre, c in filas]


# ── Alertas ───────────────────────────────────────────────────────────────────

@router.get("/alertas", response_model=AlertaResponse)
async def alertas(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Producto).where(
            Producto.negocio_id == current_user.negocio_id,
            Producto.activo == True,
        )
    )
    todos = result.scalars().all()
    hoy = date.today()
    bajo_stock = []
    por_vencer = []
    for p in todos:
        r = _producto_to_response(p)
        if r.alerta_stock:
            bajo_stock.append(r)
        if r.alerta_vencimiento:
            por_vencer.append(r)
    return AlertaResponse(
        productos_bajo_stock=bajo_stock,
        productos_por_vencer=por_vencer,
    )
