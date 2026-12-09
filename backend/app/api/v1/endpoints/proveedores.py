from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional
from uuid import UUID

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.proveedor import Proveedor, MovimientoProveedor, DetalleCompra, TipoMovimientoProveedor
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


# [v2.2] Todo lo de proveedores lo maneja el administrador del negocio. Los empleados
# solo ven la lista de proveedores, sin montos (saldo) ni historial.
async def _admin(current_user: Usuario = Depends(get_current_usuario)) -> None:
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador del negocio puede gestionar proveedores, compras y pagos")


ADMIN = [Depends(_admin)]


def _vista(p: Proveedor, usuario: Usuario) -> ProveedorResponse:
    r = ProveedorResponse.model_validate(p)
    if not usuario.es_admin:
        r.saldo = None          # sin información de dinero para empleados
        r.dias_credito = 0
    return r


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
        tipo_comprobante=m.tipo_comprobante, fecha_emision=m.fecha_emision, fecha_vencimiento=m.fecha_vencimiento,
        condicion=m.condicion, monto_pagado=float(m.monto_pagado or 0) if m.tipo == TipoMovimientoProveedor.COMPRA else None,
        medio_pago=m.medio_pago, numero_operacion=m.numero_operacion,
    )


@router.post("", response_model=ProveedorResponse, status_code=201, dependencies=ADMIN)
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

    # [v2.2] RUC/RUT/NIT validado con el país del negocio y único dentro del negocio
    from app.services import compras_service as csvc
    pais = await csvc.pais_negocio(db, current_user.negocio_id)
    ruc = csvc.validar_ruc_proveedor(data.ruc, pais)
    if ruc and (await db.execute(select(Proveedor.id).where(Proveedor.negocio_id == current_user.negocio_id,
                                                            Proveedor.ruc == ruc))).first():
        raise HTTPException(status_code=409, detail="Ya tienes un proveedor con ese número fiscal")

    proveedor = Proveedor(
        negocio_id=current_user.negocio_id,
        codigo=await csvc._siguiente_codigo(db, current_user.negocio_id),
        nombre=data.nombre,
        celular=data.celular,
        ruc=ruc,
        notas=data.notas,
        nombre_comercial=data.nombre_comercial, direccion=data.direccion, email=data.email,
        vendedor=data.vendedor, dias_credito=data.dias_credito or 0,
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
    return [_vista(p, current_user) for p in result.scalars().all()]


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
    return _vista(proveedor, current_user)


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
    cambios = data.model_dump(exclude_none=True)
    if "ruc" in cambios:
        from app.services import compras_service as csvc
        cambios["ruc"] = csvc.validar_ruc_proveedor(cambios["ruc"], await csvc.pais_negocio(db, current_user.negocio_id))
        if cambios["ruc"] and (await db.execute(select(Proveedor.id).where(
                Proveedor.negocio_id == current_user.negocio_id, Proveedor.ruc == cambios["ruc"],
                Proveedor.id != proveedor.id))).first():
            raise HTTPException(status_code=409, detail="Ya tienes otro proveedor con ese número fiscal")
    for field, value in cambios.items():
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


@router.get("/{proveedor_id}/movimientos", response_model=list[MovimientoProveedorResponse], dependencies=ADMIN)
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

    # [v2.2] Misma lógica que /compras: revierte stock (si no se vendió ya), costo
    # promedio, pagos aplicados y deuda.
    from app.services import compras_service as csvc
    await csvc.eliminar_movimiento(db, current_user, mov)
    await db.commit()
    await notificar_negocio(current_user.negocio_id, "movimiento_proveedor_creado", {"proveedor_id": str(proveedor_id)})


@router.patch("/{proveedor_id}/movimientos/{movimiento_id}", response_model=MovimientoProveedorResponse, dependencies=ADMIN)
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
    dependencies=[*ADMIN, Depends(verificar_limite_operacion)],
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

    # [v2.2] Versiones anteriores de la app: misma lógica que /compras y /compras/pagos.
    # Una COMPRA sin comprobante queda al crédito (deuda); un PAGO se aplica FIFO.
    from app.schemas.compras import CompraCreate, LineaCompra, PagoCreate
    from app.services import compras_service as csvc
    if data.tipo == TipoMovimientoProveedor.PAGO:
        mov = await csvc.registrar_pago(db, current_user, PagoCreate(
            proveedor_id=proveedor_id, monto=data.monto, descripcion=data.descripcion), permitir_exceso=False,
            transcripcion=data.transcripcion_voz)
    else:
        serie, numero = csvc.normalizar_serie_numero(data.numero_comprobante, None) if data.numero_comprobante else (None, None)
        if serie and not numero:
            serie, numero = None, serie
        lineas = []
        for det in data.detalles:
            p = await csvc._producto(db, current_user.negocio_id, det.producto_id)
            lineas.append(LineaCompra(producto_id=p.id, descripcion=p.nombre, cantidad=det.cantidad_compra,
                                      factor=p.factor_conversion or 1, costo_unitario=det.costo_unitario_compra))
        mov = await csvc.registrar_compra(db, current_user, CompraCreate(
            proveedor_id=proveedor_id, tipo_comprobante=("FACTURA" if data.tiene_igv else "OTRO"),
            serie=serie, numero=numero, condicion="CREDITO", total=data.monto, con_impuesto=data.tiene_igv,
            impuesto=data.monto_igv, descripcion=data.descripcion, transcripcion_voz=data.transcripcion_voz,
            lineas=lineas))
    await registrar_operacion(current_user.negocio_id, db)
    await notificar_negocio(current_user.negocio_id, "movimiento_proveedor_creado", {"proveedor_id": str(proveedor_id)})
    detalles = (await db.execute(select(DetalleCompra).where(DetalleCompra.movimiento_id == mov.id))).scalars().all()
    m = (await db.execute(select(MovimientoProveedor).where(MovimientoProveedor.id == mov.id))).scalar_one()
    return _movimiento_to_response(m, detalles)


@router.post("/voz/interpretar", response_model=VozInterpretado, dependencies=ADMIN)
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
