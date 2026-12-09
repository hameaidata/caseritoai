from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional
from uuid import UUID

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.proveedor import Proveedor, MovimientoProveedor, DetalleCompra, TipoMovimientoProveedor
from app.models.inventario import Producto, MovimientoKardex, TipoKardex
from app.schemas.proveedor import (
    ProveedorCreate, ProveedorUpdate, ProveedorResponse,
    MovimientoProveedorCreate, MovimientoProveedorUpdate, MovimientoProveedorResponse, DetalleCompraResponse,
    VozRequest, VozInterpretado, ItemVoz,
)
from app.api.v1.deps import get_current_usuario
from app.middleware.suscripcion import verificar_limite_operacion, registrar_operacion
from app.services.voz_service import procesar_voz
from app.services.realtime_service import notificar_negocio

router = APIRouter(prefix="/proveedores", tags=["Proveedores"])


def _generar_codigo(numero: int) -> str:
    return f"PROV-{numero:06d}"


def _movimiento_to_response(m: MovimientoProveedor, detalles: list[DetalleCompra]) -> MovimientoProveedorResponse:
    """
    Construye MovimientoProveedorResponse a mano en vez de
    MovimientoProveedorResponse.model_validate(m). IMPORTANTE: model_validate(m)
    intenta leer m.detalles, una relación lazy de SQLAlchemy async — acceder a
    ella fuera de un await dispara MissingGreenlet y tumba el endpoint con 500
    (esto es lo que dejaba la pantalla de proveedor en blanco al abrirla).
    Como los detalles ya se consultan aparte, los pasamos directo.
    """
    return MovimientoProveedorResponse(
        id=m.id,
        tipo=m.tipo,
        descripcion=m.descripcion,
        monto=float(m.monto),
        saldo_anterior=float(m.saldo_anterior),
        saldo_resultante=float(m.saldo_resultante),
        eliminado=m.eliminado,
        tiene_igv=m.tiene_igv,
        subtotal_sin_igv=float(m.subtotal_sin_igv) if m.subtotal_sin_igv is not None else None,
        monto_igv=float(m.monto_igv) if m.monto_igv is not None else None,
        numero_comprobante=m.numero_comprobante,
        detalles=[DetalleCompraResponse.model_validate(d) for d in detalles],
        created_at=m.created_at,
    )


@router.post("", response_model=ProveedorResponse, status_code=201)
async def crear_proveedor(
    data: ProveedorCreate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Proveedor).where(
            Proveedor.negocio_id == current_user.negocio_id,
            Proveedor.nombre == data.nombre,
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Ya existe un proveedor con ese nombre")

    result2 = await db.execute(
        select(Proveedor).where(Proveedor.negocio_id == current_user.negocio_id).order_by(Proveedor.created_at.desc()).limit(1)
    )
    ultimo = result2.scalar_one_or_none()
    numero = int(ultimo.codigo.split("-")[1]) + 1 if ultimo else 1

    proveedor = Proveedor(
        negocio_id=current_user.negocio_id,
        codigo=_generar_codigo(numero),
        nombre=data.nombre,
        celular=data.celular,
        ruc=data.ruc,
        notas=data.notas,
    )
    db.add(proveedor)
    await db.commit()
    await db.refresh(proveedor)
    await notificar_negocio(current_user.negocio_id, "proveedor_creado")
    return proveedor


@router.get("", response_model=list[ProveedorResponse])
async def listar_proveedores(
    q: Optional[str] = Query(None),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    query = select(Proveedor).where(Proveedor.negocio_id == current_user.negocio_id, Proveedor.activo.is_not(False))
    if q:
        query = query.where(Proveedor.nombre.ilike(f"%{q}%"))
    query = query.order_by(Proveedor.nombre)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/{proveedor_id}", response_model=ProveedorResponse)
async def obtener_proveedor(
    proveedor_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Proveedor).where(Proveedor.id == proveedor_id, Proveedor.negocio_id == current_user.negocio_id)
    )
    proveedor = result.scalar_one_or_none()
    if not proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    return proveedor


@router.patch("/{proveedor_id}", response_model=ProveedorResponse)
async def actualizar_proveedor(
    proveedor_id: UUID,
    data: ProveedorUpdate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    # El frontend ya oculta esta pantalla a quien no es admin (el modal de
    # editar en proveedores/[id]/index.tsx está envuelto en `esAdmin`), pero
    # el endpoint en sí no lo exigía — cualquiera con el JWT del negocio
    # podía editar/eliminar un proveedor llamando la API directo. Se cierra
    # acá esa brecha.
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador del negocio puede editar los datos del proveedor")

    result = await db.execute(
        select(Proveedor).where(Proveedor.id == proveedor_id, Proveedor.negocio_id == current_user.negocio_id)
    )
    proveedor = result.scalar_one_or_none()
    if not proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(proveedor, field, value)
    await db.commit()
    await db.refresh(proveedor)
    return proveedor


@router.delete("/{proveedor_id}", status_code=204)
async def eliminar_proveedor(
    proveedor_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    if not current_user.es_admin:
        await notificar_negocio(
            current_user.negocio_id,
            "intento_no_autorizado",
            {"accion": "eliminar_proveedor", "usuario": current_user.nombre, "proveedor_id": str(proveedor_id)},
        )
        raise HTTPException(status_code=403, detail="Solo el administrador del negocio puede eliminar un proveedor")

    result = await db.execute(
        select(Proveedor).where(Proveedor.id == proveedor_id, Proveedor.negocio_id == current_user.negocio_id)
    )
    proveedor = result.scalar_one_or_none()
    if not proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    proveedor.activo = False
    await db.commit()


@router.get("/{proveedor_id}/movimientos", response_model=list[MovimientoProveedorResponse])
async def historial_movimientos(
    proveedor_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(MovimientoProveedor)
        .where(
            MovimientoProveedor.proveedor_id == proveedor_id,
            MovimientoProveedor.negocio_id == current_user.negocio_id,
            MovimientoProveedor.eliminado == False,
        )
        .order_by(MovimientoProveedor.created_at.desc())
        .limit(200)
    )
    movimientos = result.scalars().all()

    # Cargar detalles para cada movimiento
    responses = []
    for m in movimientos:
        det_result = await db.execute(
            select(DetalleCompra).where(DetalleCompra.movimiento_id == m.id)
        )
        detalles = det_result.scalars().all()
        responses.append(_movimiento_to_response(m, detalles))
    return responses


@router.delete("/{proveedor_id}/movimientos/{movimiento_id}", status_code=204)
async def eliminar_movimiento(
    proveedor_id: UUID,
    movimiento_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Elimina (soft-delete) un movimiento de proveedor y ajusta el saldo.
    Si la compra tenía productos asociados, revierte el stock (DEVOLUCION_COMPRA en kardex).

    Solo el administrador del negocio puede borrar — una vez guardado, un
    movimiento es parte del historial financiero del negocio (auditoría);
    un usuario normal solo puede corregir descripción/comprobante vía
    PATCH (ver actualizar_movimiento), nunca borrar ni cambiar el monto.
    Si alguien sin permiso intenta borrar de todas formas (ej. llamando la
    API directo, saltándose la UI), se avisa al admin por tiempo real.
    """
    if not current_user.es_admin:
        await notificar_negocio(
            current_user.negocio_id,
            "intento_no_autorizado",
            {"accion": "eliminar_movimiento_proveedor", "usuario": current_user.nombre, "proveedor_id": str(proveedor_id)},
        )
        raise HTTPException(status_code=403, detail="Solo el administrador del negocio puede eliminar movimientos")

    result = await db.execute(
        select(MovimientoProveedor).where(
            MovimientoProveedor.id == movimiento_id,
            MovimientoProveedor.proveedor_id == proveedor_id,
            MovimientoProveedor.negocio_id == current_user.negocio_id,
            MovimientoProveedor.eliminado == False,
        )
    )
    mov = result.scalar_one_or_none()
    if not mov:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado")

    result2 = await db.execute(
        select(Proveedor).where(Proveedor.id == proveedor_id, Proveedor.negocio_id == current_user.negocio_id)
    )
    proveedor = result2.scalar_one_or_none()
    if proveedor:
        if mov.tipo == TipoMovimientoProveedor.COMPRA:
            proveedor.saldo = float(proveedor.saldo) - float(mov.monto)
        else:
            proveedor.saldo = float(proveedor.saldo) + float(mov.monto)

    # Revertir stock si la compra tenía productos
    if mov.tipo == TipoMovimientoProveedor.COMPRA:
        det_result = await db.execute(
            select(DetalleCompra).where(DetalleCompra.movimiento_id == mov.id)
        )
        detalles = det_result.scalars().all()
        for det in detalles:
            prod_result = await db.execute(select(Producto).where(Producto.id == det.producto_id))
            p = prod_result.scalar_one_or_none()
            if p:
                nuevo_stock = p.stock_actual - det.cantidad_stock
                if nuevo_stock < 0:
                    nuevo_stock = 0
                p.stock_actual = nuevo_stock
                kardex = MovimientoKardex(
                    negocio_id=current_user.negocio_id,
                    producto_id=p.id,
                    usuario_id=current_user.id,
                    tipo=TipoKardex.DEVOLUCION_COMPRA,
                    cantidad=det.cantidad_stock,
                    costo_unitario=float(det.costo_unitario_stock),
                    saldo_resultante=nuevo_stock,
                    referencia_tipo="COMPRA",
                    referencia_id=mov.id,
                    descripcion=f"Reversión compra eliminada",
                )
                db.add(kardex)

    mov.eliminado = True
    await db.commit()


@router.patch("/{proveedor_id}/movimientos/{movimiento_id}", response_model=MovimientoProveedorResponse)
async def actualizar_movimiento(
    proveedor_id: UUID,
    movimiento_id: UUID,
    data: MovimientoProveedorUpdate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Corrige la descripción/comprobante de un movimiento ya guardado.
    A diferencia de eliminar, esto SÍ lo puede usar cualquier usuario del
    negocio (no solo el admin) — el schema MovimientoProveedorUpdate
    deliberadamente no acepta monto/tipo, así que no hay forma de que esto
    afecte el saldo del proveedor ni el historial financiero.
    """
    result = await db.execute(
        select(MovimientoProveedor).where(
            MovimientoProveedor.id == movimiento_id,
            MovimientoProveedor.proveedor_id == proveedor_id,
            MovimientoProveedor.negocio_id == current_user.negocio_id,
            MovimientoProveedor.eliminado == False,
        )
    )
    mov = result.scalar_one_or_none()
    if not mov:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado")

    for field, value in data.model_dump(exclude_none=True).items():
        setattr(mov, field, value)
    await db.commit()
    await db.refresh(mov)

    det_result = await db.execute(select(DetalleCompra).where(DetalleCompra.movimiento_id == mov.id))
    detalles = det_result.scalars().all()
    return _movimiento_to_response(mov, detalles)


@router.post(
    "/{proveedor_id}/movimientos",
    response_model=MovimientoProveedorResponse,
    status_code=201,
    dependencies=[Depends(verificar_limite_operacion)],
)
async def registrar_movimiento(
    proveedor_id: UUID,
    data: MovimientoProveedorCreate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Registra una compra o pago a proveedor.
    Si es COMPRA con detalles de productos, actualiza stock automáticamente
    usando el factor de conversión (unidad_compra → unidad_venta).
    """
    result = await db.execute(
        select(Proveedor).where(Proveedor.id == proveedor_id, Proveedor.negocio_id == current_user.negocio_id)
    )
    proveedor = result.scalar_one_or_none()
    if not proveedor:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")

    saldo_anterior = float(proveedor.saldo)

    # Un PAGO reduce lo que se le debe al proveedor — si no hay deuda
    # (saldo <= 0), no tiene sentido registrar un pago (antes se aceptaba
    # cualquier monto positivo aunque el proveedor estuviera en 0, dejando
    # el saldo en negativo sin motivo real).
    if data.tipo == TipoMovimientoProveedor.PAGO and saldo_anterior <= 0:
        raise HTTPException(
            status_code=400,
            detail="Este proveedor no tiene deuda pendiente — no se puede registrar un pago",
        )

    if data.tipo == TipoMovimientoProveedor.COMPRA:
        nuevo_saldo = saldo_anterior + data.monto
    else:
        nuevo_saldo = saldo_anterior - data.monto

    proveedor.saldo = nuevo_saldo

    movimiento = MovimientoProveedor(
        proveedor_id=proveedor_id,
        negocio_id=current_user.negocio_id,
        tipo=data.tipo,
        descripcion=data.descripcion,
        monto=data.monto,
        saldo_anterior=saldo_anterior,
        saldo_resultante=nuevo_saldo,
        transcripcion_voz=data.transcripcion_voz,
        tiene_igv=data.tiene_igv,
        subtotal_sin_igv=data.subtotal_sin_igv,
        monto_igv=data.monto_igv,
        numero_comprobante=data.numero_comprobante,
    )
    db.add(movimiento)
    await db.flush()

    # Procesar líneas de producto si es COMPRA
    detalles_resp = []
    if data.tipo == TipoMovimientoProveedor.COMPRA and data.detalles:
        for det in data.detalles:
            prod_result = await db.execute(
                select(Producto).where(
                    Producto.id == det.producto_id,
                    Producto.negocio_id == current_user.negocio_id,
                    Producto.activo == True,
                )
            )
            p = prod_result.scalar_one_or_none()
            if not p:
                raise HTTPException(404, f"Producto {det.producto_id} no encontrado")

            # Conversión unidad_compra → unidad_venta
            factor = p.factor_conversion
            cantidad_stock = det.cantidad_compra * factor
            costo_por_stock = det.costo_unitario_compra / factor if factor > 0 else det.costo_unitario_compra
            subtotal_det = det.cantidad_compra * det.costo_unitario_compra

            # Actualizar costo promedio ponderado
            stock_anterior = p.stock_actual
            costo_anterior = float(p.costo_promedio)
            nuevo_stock = stock_anterior + cantidad_stock
            if nuevo_stock > 0:
                nuevo_costo_prom = (
                    (stock_anterior * costo_anterior + cantidad_stock * costo_por_stock) / nuevo_stock
                )
                p.costo_promedio = round(nuevo_costo_prom, 4)
            p.stock_actual = nuevo_stock

            # Kardex
            kardex = MovimientoKardex(
                negocio_id=current_user.negocio_id,
                producto_id=p.id,
                usuario_id=current_user.id,
                tipo=TipoKardex.ENTRADA_COMPRA,
                cantidad=cantidad_stock,
                costo_unitario=costo_por_stock,
                saldo_resultante=nuevo_stock,
                referencia_tipo="COMPRA",
                referencia_id=movimiento.id,
                descripcion=f"Compra a {proveedor.nombre}",
            )
            db.add(kardex)

            detalle = DetalleCompra(
                movimiento_id=movimiento.id,
                negocio_id=current_user.negocio_id,
                producto_id=det.producto_id,
                descripcion=p.nombre,
                unidad_compra=p.unidad_compra.value,
                cantidad_compra=det.cantidad_compra,
                factor_conversion=factor,
                cantidad_stock=cantidad_stock,
                costo_unitario_compra=det.costo_unitario_compra,
                costo_unitario_stock=costo_por_stock,
                subtotal=subtotal_det,
            )
            db.add(detalle)
            detalles_resp.append(detalle)

    await db.commit()
    await db.refresh(movimiento)
    await registrar_operacion(current_user.negocio_id, db)
    await notificar_negocio(current_user.negocio_id, "movimiento_proveedor_creado", {"proveedor_id": str(proveedor_id)})

    return _movimiento_to_response(movimiento, detalles_resp)


@router.post("/voz/interpretar", response_model=VozInterpretado)
async def interpretar_voz(
    data: VozRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    try:
        resultado = await procesar_voz(
            audio_base64=data.audio_base64,
            texto=data.texto,
            contexto="proveedor",
            negocio_id=current_user.negocio_id,
            db=db,
            usuario=current_user,  # [v2.1] minutos de voz del plan + registro de consumo
        )
    except Exception as e:
        from app.services.voz_service import error_voz_http
        raise error_voz_http(e) from None  # [v2.1] mensaje claro (sin saldo, clave inválida...)

    if resultado.get("error"):
        raise HTTPException(status_code=422, detail=resultado["error"])

    items = [
        ItemVoz(
            descripcion=i.get("descripcion", "") or "",
            monto=float(i.get("monto", 0) or 0),
            confianza=i.get("confianza", "baja"),
        )
        for i in resultado.get("items", [])
    ]
    return VozInterpretado(items=items, transcripcion=resultado.get("transcripcion", "") or "")
