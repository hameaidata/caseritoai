from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.venta import Venta, DetalleVenta, TipoPago, EstadoVenta
from app.models.inventario import Producto, MovimientoKardex, TipoKardex
from app.schemas.venta import (VentaCreate, VentaResponse, DetalleVentaResponse, PagoVentaOut, CorregirPagoRequest,
                               CorregirProductosRequest, MotivoRequest, CambioVentaResponse)
from app.models.venta import PagoVenta, CambioVenta
from app.services import ventas_service as vsvc
from app.api.v1.deps import get_current_usuario
from app.middleware.suscripcion import verificar_limite_operacion, registrar_operacion
from app.services.realtime_service import notificar_negocio

router = APIRouter(prefix="/ventas", tags=["Ventas"])


def _generar_codigo_venta(numero: int) -> str:
    return f"VTA-{numero:06d}"


def _venta_to_response(v: Venta, detalles: list[DetalleVenta], pagos: list[PagoVenta] | None = None,
                       usuario: Usuario | None = None) -> VentaResponse:
    """
    Construye VentaResponse a mano en vez de VentaResponse.model_validate(v).
    IMPORTANTE: model_validate(v) intenta leer v.detalles, que es una relación
    lazy de SQLAlchemy async — acceder a ella fuera de un await dispara
    MissingGreenlet y tumba el endpoint con 500. Como los detalles ya se
    consultan aparte, los pasamos directo y evitamos tocar v.detalles.
    """
    return VentaResponse(
        id=v.id,
        codigo=v.codigo,
        tipo_pago=v.tipo_pago,
        metodo_pago=v.metodo_pago,
        cliente_id=v.cliente_id,
        subtotal=float(v.subtotal),
        igv=float(v.igv),
        total=float(v.total),
        estado=v.estado,
        notas=v.notas,
        created_at=v.created_at,
        detalles=[DetalleVentaResponse.model_validate(d) for d in detalles],
        pagos=[PagoVentaOut(metodo=p.metodo, monto=float(p.monto), referencia=p.referencia) for p in (pagos or [])],
        monto_fiado=float(v.monto_fiado or 0),
        corregida=bool(v.corregida),
        anulacion_solicitada=v.anulacion_solicitada_at is not None and v.estado == EstadoVenta.ACTIVA,
        anulacion_motivo=v.anulacion_motivo,
        usuario_id=v.usuario_id,
        puede_corregir=bool(usuario and vsvc.puede_corregir(usuario, v)),
    )


async def _respuesta(db, v: Venta, usuario: Usuario) -> VentaResponse:
    det = (await db.execute(select(DetalleVenta).where(DetalleVenta.venta_id == v.id))).scalars().all()
    pagos = (await db.execute(select(PagoVenta).where(PagoVenta.venta_id == v.id))).scalars().all()
    return _venta_to_response(v, det, pagos, usuario)


async def _venta(db, usuario: Usuario, venta_id: UUID, bloquear: bool = False) -> Venta:
    q = select(Venta).where(Venta.id == venta_id, Venta.negocio_id == usuario.negocio_id)
    if bloquear:
        q = q.with_for_update()
    v = (await db.execute(q)).scalar_one_or_none()
    if not v:
        raise HTTPException(404, "Venta no encontrada")
    return v


def _solo_admin(u: Usuario, accion: str) -> None:
    if not u.es_admin:
        raise HTTPException(403, f"Solo el administrador del negocio puede {accion}")


@router.get("", response_model=list[VentaResponse])
async def listar_ventas(
    cliente_id: Optional[UUID] = Query(None),
    solicitudes: bool = Query(False, description="[v2.2] solo las que piden anulación (administrador)"),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    query = select(Venta).where(
        Venta.negocio_id == current_user.negocio_id,
        Venta.estado == EstadoVenta.ACTIVA,
    )
    if cliente_id:
        query = query.where(Venta.cliente_id == cliente_id)
    if solicitudes:
        query = query.where(Venta.anulacion_solicitada_at.is_not(None))
    query = query.order_by(Venta.created_at.desc()).limit(200)
    result = await db.execute(query)
    ventas = result.scalars().all()

    # Detalles y pagos de todas las ventas en dos consultas
    ids = [v.id for v in ventas]
    detalles, pagos = {}, {}
    if ids:
        for d in (await db.execute(select(DetalleVenta).where(DetalleVenta.venta_id.in_(ids)))).scalars().all():
            detalles.setdefault(d.venta_id, []).append(d)
        for p in (await db.execute(select(PagoVenta).where(PagoVenta.venta_id.in_(ids)))).scalars().all():
            pagos.setdefault(p.venta_id, []).append(p)
    return [_venta_to_response(v, detalles.get(v.id, []), pagos.get(v.id, []), current_user) for v in ventas]


@router.post(
    "",
    response_model=VentaResponse,
    status_code=201,
    dependencies=[Depends(verificar_limite_operacion)],
)
async def crear_venta(
    data: VentaCreate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Registra una venta:
    1. Crea Venta + DetalleVenta
    2. Descuenta stock de cada producto (SALIDA_VENTA en kardex)
    3. Si CREDITO: crea MovimientoCliente FIADO y vincula

    Validaciones:
    - CREDITO requiere cliente_id
    - CONTADO requiere metodo_pago
    - Stock suficiente por producto
    """
    # Validaciones básicas
    if not data.pagos:   # app anterior: un solo método
        if data.tipo_pago == TipoPago.CREDITO and not data.cliente_id:
            raise HTTPException(400, "Venta a crédito requiere seleccionar un cliente")
        if data.tipo_pago == TipoPago.CONTADO and not data.metodo_pago:
            raise HTTPException(400, "Venta al contado requiere método de pago")
    if not data.detalles:
        raise HTTPException(400, "La venta debe tener al menos un producto")

    # Cargar productos referenciados.
    # NOTA: las ventas NO están sujetas al stock — un vendedor puede vender un
    # producto aunque no haya registrado (o le falte) stock. El stock se
    # descuenta igual para llevar el registro, pero puede quedar en negativo;
    # eso no bloquea la venta.
    productos_map: dict[UUID, Producto] = {}
    for det in data.detalles:
        if det.producto_id:
            if det.producto_id in productos_map:
                continue
            result = await db.execute(
                select(Producto).where(
                    Producto.id == det.producto_id,
                    Producto.negocio_id == current_user.negocio_id,
                    Producto.activo == True,
                )
            )
            p = result.scalar_one_or_none()
            if not p:
                raise HTTPException(404, f"Producto {det.producto_id} no encontrado")
            if p.precio_pendiente:  # [v2.2] creado desde una compra y aún sin precio de venta
                raise HTTPException(409, f"\"{p.nombre}\" todavía no tiene precio de venta. "
                                         "Pídele al administrador que lo ponga en Inventario → Productos sin precio.")
            productos_map[det.producto_id] = p

    # Calcular totales
    subtotal = sum(
        round(d.cantidad * d.precio_unitario - d.descuento, 2)
        for d in data.detalles
    )
    total = round(subtotal + data.igv, 2)
    # [v2.2] Pago dividido: se valida antes de tocar stock o deudas
    pagos = (vsvc.validar_pagos(data.pagos, vsvc.d2(total)) if data.pagos
             else vsvc.pagos_legacy(data.tipo_pago, data.metodo_pago, vsvc.d2(total)))
    if any(p["metodo"] == "FIADO" for p in pagos) and not data.cliente_id:
        raise HTTPException(400, "Venta a crédito requiere seleccionar un cliente")

    # Generar código VTA
    ultimo = await db.execute(
        select(Venta).where(Venta.negocio_id == current_user.negocio_id).order_by(Venta.created_at.desc()).limit(1)
    )
    ultimo_obj = ultimo.scalar_one_or_none()
    num = int(ultimo_obj.codigo.split("-")[1]) + 1 if ultimo_obj else 1

    # Crear venta
    venta = Venta(
        negocio_id=current_user.negocio_id,
        usuario_id=current_user.id,
        codigo=_generar_codigo_venta(num),
        tipo_pago=data.tipo_pago,
        metodo_pago=data.metodo_pago,
        cliente_id=data.cliente_id,
        subtotal=subtotal,
        igv=data.igv,
        total=total,
        notas=data.notas,
    )
    db.add(venta)
    await db.flush()  # obtener venta.id

    # Crear detalles + actualizar stock
    detalles_creados = []
    for det in data.detalles:
        costo = 0.0
        if det.producto_id and det.producto_id in productos_map:
            p = productos_map[det.producto_id]
            costo = float(p.costo_promedio)

            # Actualizar stock
            nuevo_stock = p.stock_actual - det.cantidad
            p.stock_actual = nuevo_stock

            # Kardex
            kardex = MovimientoKardex(
                negocio_id=current_user.negocio_id,
                producto_id=p.id,
                usuario_id=current_user.id,
                tipo=TipoKardex.SALIDA_VENTA,
                cantidad=det.cantidad,
                costo_unitario=costo,
                precio_unitario=det.precio_unitario,
                saldo_resultante=nuevo_stock,
                referencia_tipo="VENTA",
                referencia_id=venta.id,
                descripcion=f"Venta {venta.codigo}",
            )
            db.add(kardex)

        linea_subtotal = round(det.cantidad * det.precio_unitario - det.descuento, 2)
        detalle = DetalleVenta(
            venta_id=venta.id,
            negocio_id=current_user.negocio_id,
            producto_id=det.producto_id,
            descripcion=det.descripcion,
            cantidad=det.cantidad,
            precio_unitario=det.precio_unitario,
            descuento=det.descuento,
            subtotal=linea_subtotal,
            costo_unitario=costo,
        )
        db.add(detalle)
        detalles_creados.append(detalle)

    # [v2.2] Partes del pago; la parte FIADO crea la deuda del cliente
    await vsvc.aplicar_pagos(db, current_user, venta, pagos, data.cliente_id)

    await db.commit()
    await db.refresh(venta)
    await registrar_operacion(current_user.negocio_id, db)
    await notificar_negocio(current_user.negocio_id, "venta_creada")

    return await _respuesta(db, venta, current_user)


@router.get("/{venta_id}", response_model=VentaResponse)
async def obtener_venta(
    venta_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Venta).where(
            Venta.id == venta_id,
            Venta.negocio_id == current_user.negocio_id,
        )
    )
    v = result.scalar_one_or_none()
    if not v:
        raise HTTPException(404, "Venta no encontrada")
    return await _respuesta(db, v, current_user)


@router.delete("/{venta_id}", status_code=204)
async def anular_venta(
    venta_id: UUID,
    motivo: Optional[str] = Query(None, max_length=300),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Anula una venta (versión anterior de la app). [v2.2] Solo el administrador."""
    _solo_admin(current_user, "anular ventas. Puedes solicitar la anulación.")
    v = await _venta(db, current_user, venta_id, bloquear=True)
    await vsvc.anular(db, current_user, v, motivo or "Anulada por el administrador")


# ── [v2.2] Correcciones y anulación ──────────────────────────────────────────

@router.patch("/{venta_id}/pago", response_model=VentaResponse)
async def corregir_pago(venta_id: UUID, data: CorregirPagoRequest, current_user: Usuario = Depends(get_current_usuario),
                        db: AsyncSession = Depends(get_db)):
    """Cambiar el método de pago o dividirlo. Empleado: solo ventas de hoy."""
    v = await _venta(db, current_user, venta_id, bloquear=True)
    await vsvc.corregir_pago(db, current_user, v, data.pagos, data.cliente_id, data.motivo)
    return await _respuesta(db, await _venta(db, current_user, venta_id), current_user)


@router.put("/{venta_id}/productos", response_model=VentaResponse)
async def corregir_productos(venta_id: UUID, data: CorregirProductosRequest,
                             current_user: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """Cambiar cantidades, quitar o agregar productos (el stock se ajusta por la diferencia).
    Empleado: solo ventas de hoy y con los precios del catálogo."""
    v = await _venta(db, current_user, venta_id, bloquear=True)
    await vsvc.corregir_productos(db, current_user, v, data.detalles, data.pagos, data.cliente_id, data.motivo)
    return await _respuesta(db, await _venta(db, current_user, venta_id), current_user)


@router.post("/{venta_id}/anular", response_model=VentaResponse)
async def anular_con_motivo(venta_id: UUID, data: MotivoRequest, current_user: Usuario = Depends(get_current_usuario),
                            db: AsyncSession = Depends(get_db)):
    """Solo el administrador. Motivo obligatorio. También aprueba una solicitud de anulación."""
    _solo_admin(current_user, "anular ventas. Puedes solicitar la anulación.")
    v = await _venta(db, current_user, venta_id, bloquear=True)
    await vsvc.anular(db, current_user, v, data.motivo)
    return await _respuesta(db, await _venta(db, current_user, venta_id), current_user)


@router.post("/{venta_id}/solicitar-anulacion", response_model=VentaResponse)
async def solicitar_anulacion(venta_id: UUID, data: MotivoRequest, current_user: Usuario = Depends(get_current_usuario),
                              db: AsyncSession = Depends(get_db)):
    """El empleado pide anular; al administrador le llega el aviso para aprobar o rechazar."""
    v = await _venta(db, current_user, venta_id, bloquear=True)
    await vsvc.solicitar_anulacion(db, current_user, v, data.motivo)
    return await _respuesta(db, await _venta(db, current_user, venta_id), current_user)


@router.post("/{venta_id}/rechazar-anulacion", response_model=VentaResponse)
async def rechazar_anulacion(venta_id: UUID, current_user: Usuario = Depends(get_current_usuario),
                             db: AsyncSession = Depends(get_db)):
    _solo_admin(current_user, "responder solicitudes de anulación")
    v = await _venta(db, current_user, venta_id, bloquear=True)
    await vsvc.rechazar_anulacion(db, current_user, v, None)
    return await _respuesta(db, await _venta(db, current_user, venta_id), current_user)


@router.get("/{venta_id}/historial", response_model=list[CambioVentaResponse])
async def historial(venta_id: UUID, current_user: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    import json
    v = await _venta(db, current_user, venta_id)
    filas = (await db.execute(select(CambioVenta, Usuario.nombre).outerjoin(Usuario, Usuario.id == CambioVenta.usuario_id)
                              .where(CambioVenta.venta_id == v.id).order_by(CambioVenta.created_at.desc()))).all()
    return [CambioVentaResponse(tipo=c.tipo, motivo=c.motivo, usuario=n, fecha=c.created_at,
                                antes=json.loads(c.antes) if c.antes else None,
                                despues=json.loads(c.despues) if c.despues else None) for c, n in filas]


# ── Voz para ventas rápidas ────────────────────────────────────────────────────

class VozVentaRequest(BaseModel):
    texto: Optional[str] = None
    audio_base64: Optional[str] = None


class CandidatoVoz(BaseModel):
    producto_id: str
    nombre: str
    precio_venta: float


class ItemVozVenta(BaseModel):
    nombre_buscado: str       # lo que dijo el usuario
    cantidad: float
    unidad: Optional[str] = None
    # [v2.2] Emparejado en el servidor (apodos aprendidos, código, nombre, palabras)
    producto_id: Optional[str] = None
    producto_nombre: Optional[str] = None
    precio_venta: Optional[float] = None
    confianza: str = "baja"   # alta | media | baja
    candidatos: list[CandidatoVoz] = []


class VozVentaResponse(BaseModel):
    items: list[ItemVozVenta]
    texto_original: str
    fuente: str = "ia"        # reglas (sin IA de texto) | ia | vacio


class AprenderAliasRequest(BaseModel):
    alias: str = Field(min_length=2, max_length=120)
    producto_id: UUID


MAX_AUDIO_BYTES = 2 * 1024 * 1024   # ~8 min a 32 kbps; la app corta a los 30 s


async def _voz_venta(db, usuario, audio: bytes | None, texto: str | None) -> VozVentaResponse:
    from app.services import voz_ventas
    from app.services.voz_service import error_voz_http

    try:
        r = await voz_ventas.procesar(db, usuario, audio, texto)
    except HTTPException:
        raise
    except Exception as e:
        raise error_voz_http(e, "interpretar la voz") from None
    return VozVentaResponse(texto_original=r.texto, fuente=r.fuente, items=[ItemVozVenta(
        nombre_buscado=i.nombre_buscado, cantidad=i.cantidad, unidad=i.unidad,
        producto_id=str(i.producto_id) if i.producto_id else None, producto_nombre=i.producto_nombre,
        precio_venta=i.precio_venta, confianza=i.confianza,
        candidatos=[CandidatoVoz(**c) for c in i.candidatos]) for i in r.items])


@router.post("/voz", response_model=VozVentaResponse)
async def voz_venta(
    audio: Optional[UploadFile] = File(None),
    texto: Optional[str] = Form(None),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """[v2.2] Venta por voz con el audio como archivo (multipart): ~33% menos datos que base64
    y sin decodificar en el servidor. Campo `audio` (m4a) o `texto`."""
    datos = await audio.read(MAX_AUDIO_BYTES + 1) if audio is not None else None
    if datos is not None and len(datos) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "El audio es muy largo. Dicta la venta en menos de 30 segundos.")
    if not datos and not (texto or "").strip():
        raise HTTPException(400, "Debes enviar texto o audio")
    return await _voz_venta(db, current_user, datos or None, texto)


@router.post("/voz/interpretar", response_model=VozVentaResponse)
async def interpretar_voz_venta(
    data: VozVentaRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Versión anterior (audio en base64), para las apps que aún no se actualizan.
    Usa el mismo flujo que POST /ventas/voz."""
    import base64
    import binascii

    if not data.texto and not data.audio_base64:
        raise HTTPException(400, "Debes enviar texto o audio")
    audio = None
    if data.audio_base64 and not data.texto:
        try:
            audio = base64.b64decode(data.audio_base64.split(",")[-1])
        except (binascii.Error, ValueError):
            raise HTTPException(400, "El audio no es válido") from None
        if len(audio) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "El audio es muy largo. Dicta la venta en menos de 30 segundos.")
    return await _voz_venta(db, current_user, audio, data.texto)


@router.post("/voz/aprender")
async def aprender_alias_voz(
    data: AprenderAliasRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """[v2.2] "Así llaman a este producto": cuando el vendedor elige a mano el producto de un
    término que la voz no encontró (o corrigió), la próxima vez sale directo."""
    from app.services import voz_ventas

    clave = await voz_ventas.aprender(db, current_user.negocio_id, data.alias, data.producto_id)
    if not clave:
        raise HTTPException(404, "Producto no encontrado")
    return {"alias": clave, "producto_id": str(data.producto_id)}
