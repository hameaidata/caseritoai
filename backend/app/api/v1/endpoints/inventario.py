from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional

from pydantic import BaseModel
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
    FilaPrecio, HistorialPrecioResponse, PreciosRequest, ProductoPrecio, ResultadoPrecios,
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
        precio_pendiente=bool(p.precio_pendiente),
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
    if data.codigo and data.codigo.strip():
        from app.services.inventario_excel_service import clave_codigo
        clave = clave_codigo(data.codigo)
        for p_id, p_nombre, p_codigo in (await db.execute(select(Producto.id, Producto.nombre, Producto.codigo).where(
                Producto.negocio_id == current_user.negocio_id, Producto.activo == True,  # noqa: E712
                Producto.codigo.is_not(None)))).all():
            if clave_codigo(p_codigo) == clave:
                raise HTTPException(409, f"Ya existe el producto «{p_nombre}» con el código {p_codigo}. "
                                         "Para subir su stock usa Ajustar stock en ese producto.")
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
    vista_previa: bool = Query(False),
    decisiones: Optional[str] = Form(None),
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

    # [v2.2] vista_previa=true: informa qué códigos ya existen (y con qué nombre) sin guardar.
    # decisiones = JSON {"00001": "actual" | "nuevo"}: qué nombre conservar en cada código repetido.
    import json
    try:
        elegidas = json.loads(decisiones) if decisiones else {}
        if not isinstance(elegidas, dict):
            raise ValueError
    except ValueError:
        raise HTTPException(400, "Las decisiones de nombre no son válidas") from None
    contenido = await archivo.read()
    resultado = await importar_productos_excel(
        contenido, current_user.negocio_id, current_user.id, db,
        vista_previa=vista_previa, decisiones=elegidas,
    )
    if resultado["creados"] > 0 or resultado.get("actualizados"):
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
    # [v2.2] El precio va al historial; un producto bloqueado (creado desde una compra)
    # solo lo desbloquea el administrador al ponerle precio.
    precio = cambios.pop("precio_venta", None)
    for field, value in cambios.items():
        setattr(p, field, value)
    if precio is not None and float(precio) != float(p.precio_venta or 0) or (precio and p.precio_pendiente):
        if p.precio_pendiente and not current_user.es_admin:
            raise HTTPException(403, "Solo el administrador puede ponerle precio a un producto nuevo de una compra")
        if precio and precio > 0:
            from app.services.compras_service import aplicar_precio
            await aplicar_precio(db, current_user, p, precio, "MANUAL")
        else:
            p.precio_venta = 0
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

# ── [v2.2] Precios de venta: pendientes, guardar, Excel e historial (solo administrador) ──

def _admin_precios(u: Usuario) -> None:
    if not u.es_admin:
        raise HTTPException(403, "Solo el administrador del negocio puede ver y cambiar precios pendientes")


@router.get("/precios/pendientes", response_model=list[ProductoPrecio])
async def precios_pendientes(current_user: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _admin_precios(current_user)
    from app.services.compras_service import productos_por_precio
    return await productos_por_precio(db, current_user.negocio_id)


@router.put("/precios", response_model=ResultadoPrecios)
async def guardar_precios(data: PreciosRequest, current_user: Usuario = Depends(get_current_usuario),
                          db: AsyncSession = Depends(get_db)):
    _admin_precios(current_user)
    from app.services.compras_service import guardar_precios as guardar
    from app.services.realtime_service import notificar_negocio
    res = await guardar(db, current_user, data.items, data.origen)
    if res.actualizados:
        await notificar_negocio(current_user.negocio_id, "productos_actualizados", {"precios": res.actualizados})
    return res


@router.get("/precios/excel")
async def precios_excel(todos: bool = False, current_user: Usuario = Depends(get_current_usuario),
                        db: AsyncSession = Depends(get_db)):
    """Excel solo con los productos que necesitan precio (o todos con todos=true)."""
    _admin_precios(current_user)
    import io
    from fastapi.responses import StreamingResponse
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from app.services.compras_service import productos_por_precio
    if todos:
        prods = (await db.execute(select(Producto).where(Producto.negocio_id == current_user.negocio_id,
                                                         Producto.activo == True).order_by(Producto.nombre))).scalars().all()  # noqa: E712
        filas = [(p.id, p.nombre, p.unidad_venta.value, p.stock_actual, float(p.costo_promedio or 0),
                  "", float(p.precio_venta or 0), "Bloqueado" if p.precio_pendiente else "") for p in prods]
    else:
        filas = [(x.producto_id, x.nombre, x.unidad_venta, x.stock_actual, x.costo_por_unidad, x.ultimo_proveedor or "",
                  x.precio_venta, {"BLOQUEADO": "Bloqueado: sin precio", "SIN_PRECIO": "Precio 0",
                                   "PERDIDA": "Costo ≥ precio"}[x.motivo])
                 for x in await productos_por_precio(db, current_user.negocio_id)]
    wb = Workbook()
    ws = wb.active
    ws.title = "Precios"
    ws.append(["ID (no tocar)", "Producto", "Unidad de venta", "Stock", "Costo por unidad", "Último proveedor",
               "Precio actual", "Motivo", "PRECIO DE VENTA NUEVO"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1E3A8A")
    ws["I1"].fill = PatternFill("solid", fgColor="A97A35")
    for i, (pid, nombre, und, stock, costo, prov, precio, motivo) in enumerate(filas, 2):
        ws.append([str(pid), nombre, und, stock, round(costo, 4), prov, precio, motivo, None])
        ws.cell(i, 9).fill = PatternFill("solid", fgColor="FFF4D6")
    ws.column_dimensions["A"].hidden = True
    for col, w in zip("BCDEFGHI", (40, 10, 10, 14, 26, 13, 22, 22)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "B2"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": 'attachment; filename="precios_pendientes.xlsx"'})


@router.post("/precios/importar-excel", response_model=list[FilaPrecio])
async def precios_importar_excel(archivo: UploadFile = File(...), current_user: Usuario = Depends(get_current_usuario),
                                 db: AsyncSession = Depends(get_db)):
    """Lee el Excel de precios completado: devuelve la vista previa (solo filas con precio
    nuevo). La app confirma con PUT /inventario/precios (origen EXCEL). Solo cambia precios."""
    _admin_precios(current_user)
    import io
    from openpyxl import load_workbook
    contenido = await archivo.read()
    try:
        ws = load_workbook(io.BytesIO(contenido), data_only=True, read_only=True).worksheets[0]
    except Exception:
        raise HTTPException(400, "No se pudo leer el archivo. Usa el Excel de precios descargado desde la app.") from None
    filas = list(ws.iter_rows(values_only=True))
    if not filas or "precio de venta nuevo" not in " ".join(str(c or "").lower() for c in filas[0]):
        raise HTTPException(400, "Este no es el Excel de precios. Descárgalo desde Productos sin precio.")
    cab = [str(c or "").lower() for c in filas[0]]
    i_id, i_nom, i_precio = 0, cab.index("producto") if "producto" in cab else 1, \
        next(i for i, c in enumerate(cab) if "precio de venta nuevo" in c)
    prods = {str(p.id): p for p in (await db.execute(select(Producto).where(
        Producto.negocio_id == current_user.negocio_id))).scalars().all()}
    out = []
    for f in filas[1:5001]:
        valor = f[i_precio] if i_precio < len(f) else None
        if valor in (None, ""):
            continue
        nombre = str(f[i_nom] or "")
        p = prods.get(str(f[i_id] or "").strip())
        try:
            precio = float(str(valor).replace(",", ".")) if not isinstance(valor, (int, float)) else float(valor)
        except ValueError:
            out.append(FilaPrecio(producto_id=None, nombre=nombre, error=f"\"{valor}\" no es un número"))
            continue
        if not p:
            out.append(FilaPrecio(producto_id=None, nombre=nombre, error="Producto no encontrado (no cambies la columna ID)"))
        elif precio <= 0:
            out.append(FilaPrecio(producto_id=p.id, nombre=p.nombre, error="El precio debe ser mayor a 0"))
        else:
            out.append(FilaPrecio(producto_id=p.id, nombre=p.nombre, costo_por_unidad=float(p.costo_promedio or 0),
                                  precio_actual=float(p.precio_venta or 0), precio_nuevo=round(precio, 2)))
    return out


@router.get("/productos/{producto_id}/historial-precios", response_model=list[HistorialPrecioResponse])
async def historial_precios(producto_id: UUID, current_user: Usuario = Depends(get_current_usuario),
                            db: AsyncSession = Depends(get_db)):
    _admin_precios(current_user)
    from app.models.inventario import HistorialPrecio
    from app.models.proveedor import MovimientoProveedor
    from app.services.compras_service import texto_comprobante
    filas = (await db.execute(select(HistorialPrecio, Usuario.nombre, MovimientoProveedor)
                              .outerjoin(Usuario, Usuario.id == HistorialPrecio.usuario_id)
                              .outerjoin(MovimientoProveedor, MovimientoProveedor.id == HistorialPrecio.compra_id)
                              .where(HistorialPrecio.negocio_id == current_user.negocio_id,
                                     HistorialPrecio.producto_id == producto_id)
                              .order_by(HistorialPrecio.created_at.desc()).limit(100))).all()
    return [HistorialPrecioResponse(fecha=h.created_at, precio_anterior=float(h.precio_anterior),
                                    precio_nuevo=float(h.precio_nuevo),
                                    costo_unitario=float(h.costo_unitario) if h.costo_unitario is not None else None,
                                    origen=h.origen, usuario=nombre, comprobante=texto_comprobante(c) if c else None)
            for h, nombre, c in filas]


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


# ── [v2.2] Productos duplicados: ver y fusionar (solo administrador) ─────────────────────

class FusionarRequest(BaseModel):
    conservar_id: UUID
    fusionar_ids: list[UUID]
    nombre: Optional[str] = None


@router.get("/duplicados")
async def listar_duplicados(current_user: Usuario = Depends(get_current_usuario),
                            db: AsyncSession = Depends(get_db)):
    """Grupos de productos activos con el mismo código (o, sin código, el mismo nombre)."""
    if not current_user.es_admin:
        raise HTTPException(403, "Solo el administrador del negocio puede fusionar productos")
    from app.services.duplicados_service import grupos_duplicados
    return await grupos_duplicados(db, current_user.negocio_id)


@router.post("/duplicados/fusionar", response_model=ProductoResponse)
async def fusionar_duplicados(data: FusionarRequest, current_user: Usuario = Depends(get_current_usuario),
                              db: AsyncSession = Depends(get_db)):
    """Deja un solo producto con la suma del stock y todo el historial; los demás se desactivan."""
    if not current_user.es_admin:
        raise HTTPException(403, "Solo el administrador del negocio puede fusionar productos")
    from app.services.duplicados_service import fusionar
    producto = await fusionar(db, current_user.negocio_id, current_user.id, data.conservar_id,
                              data.fusionar_ids, data.nombre)
    await notificar_negocio(current_user.negocio_id, "productos_importados")
    return producto
