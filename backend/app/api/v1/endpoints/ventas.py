from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional
from uuid import UUID
from pydantic import BaseModel

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.venta import Venta, DetalleVenta, TipoPago, EstadoVenta
from app.models.inventario import Producto, MovimientoKardex, TipoKardex
from app.models.cliente import Cliente, MovimientoCliente, TipoMovimiento
from app.schemas.venta import VentaCreate, VentaResponse, DetalleVentaResponse
from app.api.v1.deps import get_current_usuario
from app.middleware.suscripcion import verificar_limite_operacion, registrar_operacion
from app.services.realtime_service import notificar_negocio

router = APIRouter(prefix="/ventas", tags=["Ventas"])


def _generar_codigo_venta(numero: int) -> str:
    return f"VTA-{numero:06d}"


def _venta_to_response(v: Venta, detalles: list[DetalleVenta]) -> VentaResponse:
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
    )


@router.get("", response_model=list[VentaResponse])
async def listar_ventas(
    cliente_id: Optional[UUID] = Query(None),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    query = select(Venta).where(
        Venta.negocio_id == current_user.negocio_id,
        Venta.estado == EstadoVenta.ACTIVA,
    )
    if cliente_id:
        query = query.where(Venta.cliente_id == cliente_id)
    query = query.order_by(Venta.created_at.desc()).limit(200)
    result = await db.execute(query)
    ventas = result.scalars().all()

    # Cargar detalles para cada venta
    responses = []
    for v in ventas:
        det_result = await db.execute(
            select(DetalleVenta).where(DetalleVenta.venta_id == v.id)
        )
        detalles = det_result.scalars().all()
        responses.append(_venta_to_response(v, detalles))
    return responses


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
            productos_map[det.producto_id] = p

    # Calcular totales
    subtotal = sum(
        round(d.cantidad * d.precio_unitario - d.descuento, 2)
        for d in data.detalles
    )
    total = round(subtotal + data.igv, 2)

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

    # Si es CRÉDITO: crear fiado
    if data.tipo_pago == TipoPago.CREDITO and data.cliente_id:
        cliente_result = await db.execute(
            select(Cliente).where(
                Cliente.id == data.cliente_id,
                Cliente.negocio_id == current_user.negocio_id,
            )
        )
        cliente = cliente_result.scalar_one_or_none()
        if not cliente:
            raise HTTPException(404, "Cliente no encontrado")

        saldo_anterior = float(cliente.saldo)
        nuevo_saldo = saldo_anterior + total

        fiado = MovimientoCliente(
            cliente_id=data.cliente_id,
            negocio_id=current_user.negocio_id,
            tipo=TipoMovimiento.FIADO,
            descripcion=f"Venta {venta.codigo}" + (f" — {data.notas}" if data.notas else ""),
            monto=total,
            saldo_anterior=saldo_anterior,
            saldo_resultante=nuevo_saldo,
        )
        db.add(fiado)
        cliente.saldo = nuevo_saldo
        await db.flush()
        venta.movimiento_fiado_id = fiado.id

    await db.commit()
    await db.refresh(venta)
    await registrar_operacion(current_user.negocio_id, db)
    await notificar_negocio(current_user.negocio_id, "venta_creada")

    # Armar respuesta
    det_result = await db.execute(select(DetalleVenta).where(DetalleVenta.venta_id == venta.id))
    return _venta_to_response(venta, det_result.scalars().all())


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
    det_result = await db.execute(select(DetalleVenta).where(DetalleVenta.venta_id == v.id))
    return _venta_to_response(v, det_result.scalars().all())


@router.delete("/{venta_id}", status_code=204)
async def anular_venta(
    venta_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Anula una venta:
    1. Marca estado = ANULADA
    2. Devuelve stock (DEVOLUCION_VENTA en kardex)
    3. Si era CREDITO: elimina el fiado asociado y ajusta saldo cliente
    """
    result = await db.execute(
        select(Venta).where(
            Venta.id == venta_id,
            Venta.negocio_id == current_user.negocio_id,
            Venta.estado == EstadoVenta.ACTIVA,
        )
    )
    venta = result.scalar_one_or_none()
    if not venta:
        raise HTTPException(404, "Venta no encontrada o ya anulada")

    # Revertir stock
    det_result = await db.execute(select(DetalleVenta).where(DetalleVenta.venta_id == venta.id))
    detalles = det_result.scalars().all()

    for det in detalles:
        if det.producto_id:
            prod_result = await db.execute(
                select(Producto).where(Producto.id == det.producto_id)
            )
            p = prod_result.scalar_one_or_none()
            if p:
                nuevo_stock = p.stock_actual + float(det.cantidad)
                p.stock_actual = nuevo_stock
                kardex = MovimientoKardex(
                    negocio_id=current_user.negocio_id,
                    producto_id=p.id,
                    usuario_id=current_user.id,
                    tipo=TipoKardex.DEVOLUCION_VENTA,
                    cantidad=float(det.cantidad),
                    costo_unitario=float(det.costo_unitario),
                    saldo_resultante=nuevo_stock,
                    referencia_tipo="VENTA",
                    referencia_id=venta.id,
                    descripcion=f"Anulación {venta.codigo}",
                )
                db.add(kardex)

    # Si era crédito: revertir fiado
    if venta.movimiento_fiado_id:
        fiado_result = await db.execute(
            select(MovimientoCliente).where(MovimientoCliente.id == venta.movimiento_fiado_id)
        )
        fiado = fiado_result.scalar_one_or_none()
        if fiado and not fiado.eliminado:
            fiado.eliminado = True
            cli_result = await db.execute(
                select(Cliente).where(Cliente.id == venta.cliente_id)
            )
            cliente = cli_result.scalar_one_or_none()
            if cliente:
                cliente.saldo = float(cliente.saldo) - float(venta.total)

    venta.estado = EstadoVenta.ANULADA
    await db.commit()


# ── Voz para ventas rápidas ────────────────────────────────────────────────────

class VozVentaRequest(BaseModel):
    texto: Optional[str] = None
    audio_base64: Optional[str] = None


class ItemVozVenta(BaseModel):
    nombre_buscado: str       # lo que dijo el usuario
    cantidad: float
    unidad: Optional[str] = None


class VozVentaResponse(BaseModel):
    items: list[ItemVozVenta]
    texto_original: str


@router.post("/voz/interpretar", response_model=VozVentaResponse)
async def interpretar_voz_venta(
    data: VozVentaRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Interpreta texto de voz para una venta rápida.
    Extrae productos y cantidades mencionados.
    Ejemplo: "2 gaseosas 1 chifle y 3 caramelos" →
      items: [{nombre: "gaseosas", cantidad: 2}, {nombre: "chifle", cantidad: 1}, ...]
    """
    from app.services.voz_service import get_openai_client, get_openai_api_key, transcribir_audio

    if not data.texto and not data.audio_base64:
        raise HTTPException(400, "Debes enviar texto o audio")

    # Misma resolución de clave que usan fiados/proveedores: negocio → sistema → .env
    api_key = await get_openai_api_key(current_user.negocio_id, db)
    if not api_key:
        raise HTTPException(400, "No hay clave OpenAI configurada. El administrador debe configurarla en el panel.")

    client = get_openai_client(api_key)

    # ── Transcripción con Whisper si vino audio (igual que en clientes/proveedores) ──
    if data.audio_base64 and not data.texto:
        try:
            texto = await transcribir_audio(client, data.audio_base64)
        except Exception as e:
            from app.services.voz_service import error_voz_http
            raise error_voz_http(e, "transcribir el audio") from None  # [v2.1]
    else:
        texto = (data.texto or "").strip()

    if not texto:
        return VozVentaResponse(items=[], texto_original="")

    prompt = f"""Eres un asistente de ventas de bodega peruana.
Extrae de este texto los productos y cantidades mencionados para una venta.
Responde SOLO con JSON válido, sin explicaciones.

Texto: "{texto}"

Formato de respuesta:
{{
  "items": [
    {{"nombre_buscado": "nombre del producto", "cantidad": número, "unidad": "und/kg/lt o null"}},
    ...
  ]
}}

Reglas:
- Si no se indica cantidad, asume 1
- Normaliza cantidades: "una" = 1, "dos" = 2, "media" = 0.5, "docena" = 12
- nombre_buscado debe ser el nombre simple del producto (ej: "gaseosa", "arroz", "leche")
- Si mencionan "kilo" o "kg", la unidad es "kg"
- Si no hay productos reconocibles, devuelve items vacío: []"""

    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            response_format={"type": "json_object"},
            max_tokens=400,
        )
        import json
        result = json.loads(response.choices[0].message.content)
    except Exception as e:
        from app.services.voz_service import error_voz_http
        raise error_voz_http(e, "interpretar la voz") from None  # [v2.1]

    # Cada item se valida por separado: si uno viene mal formado (ej. el modelo
    # devuelve un campo inesperado) se descarta ese item en vez de tirar toda
    # la respuesta y dejar al usuario sin nada listado.
    items: list[ItemVozVenta] = []
    for i in result.get("items", []):
        try:
            items.append(ItemVozVenta(**i))
        except Exception:
            continue

    return VozVentaResponse(items=items, texto_original=texto)
