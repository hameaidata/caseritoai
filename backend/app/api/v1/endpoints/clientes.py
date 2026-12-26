from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_, text
from typing import Optional
from uuid import UUID

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.cliente import Cliente, MovimientoCliente, TipoMovimiento, EstadoCliente
from app.models.inventario import Producto, MovimientoKardex, TipoKardex
from app.schemas.cliente import (
    ClienteCreate, ClienteUpdate, ClienteResponse,
    MovimientoCreate, MovimientoResponse, CobroCreate,
    VozRequest, VozInterpretado, ItemVoz,
)
from app.api.v1.deps import get_current_usuario
from app.middleware.suscripcion import verificar_limite_operacion, registrar_operacion
from app.services.reporte_service import generar_pdf_cliente
from app.services.realtime_service import notificar_negocio

router = APIRouter(prefix="/clientes", tags=["Clientes"])


def _generar_codigo(numero: int) -> str:
    return f"CLI-{numero:06d}"


def _variantes_celular(celular: str) -> list[str]:
    """El mismo celular como pudo quedar guardado antes de normalizar (+51...)."""
    v = {celular}
    if len(celular) == 9 and celular.startswith("9"):
        v.add("51" + celular)
    return list(v)


async def _cliente_con_celular(db: AsyncSession, negocio_id, celular: str, excluir_id=None):
    q = select(Cliente).where(Cliente.negocio_id == negocio_id, Cliente.celular.in_(_variantes_celular(celular)))
    if excluir_id is not None:
        q = q.where(Cliente.id != excluir_id)
    return (await db.execute(q.limit(1))).scalar_one_or_none()


@router.post("", response_model=ClienteResponse, status_code=201)
async def crear_cliente(
    data: ClienteCreate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    # [v2.1] Candado por negocio: dos celulares del mismo negocio guardando a la
    # vez no pueden duplicar el código CLI-xxxxxx ni el mismo cliente.
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:n))"), {"n": f"cli:{current_user.negocio_id}"})

    # Celular único dentro del negocio (los clientes de otros negocios no cuentan ni se ven)
    existente = await _cliente_con_celular(db, current_user.negocio_id, data.celular)
    if existente:
        raise HTTPException(status_code=400, detail=f"Ya existe un cliente con ese celular: {existente.nombre}")

    # Código secuencial: el mayor número usado en ESTE negocio + 1. Antes se
    # tomaba "el último creado", que fallaba con fechas iguales o un código raro.
    codigos = (await db.execute(select(Cliente.codigo).where(Cliente.negocio_id == current_user.negocio_id))).scalars().all()
    numero = 1 + max((int(c[4:]) for c in codigos if c and c.startswith("CLI-") and c[4:].isdigit()), default=0)

    cliente = Cliente(
        negocio_id=current_user.negocio_id,
        codigo=_generar_codigo(numero),
        nombre=data.nombre,
        celular=data.celular,
        notas=data.notas,
    )
    db.add(cliente)
    await db.commit()
    await db.refresh(cliente)
    # Aviso a los demás celulares de ESTE negocio para que refresquen su lista.
    await notificar_negocio(current_user.negocio_id, "cliente_creado", {"cliente_id": str(cliente.id)})
    return cliente


@router.get("", response_model=list[ClienteResponse])
async def listar_clientes(
    q: Optional[str] = Query(None, description="Buscar por nombre o celular"),
    favoritos: bool = False,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    query = select(Cliente).where(
        Cliente.negocio_id == current_user.negocio_id,
        Cliente.estado == EstadoCliente.ACTIVO,
    )
    if q:
        query = query.where(or_(Cliente.nombre.ilike(f"%{q}%"), Cliente.celular.ilike(f"%{q}%")))
    if favoritos:
        query = query.where(Cliente.es_favorito == True)
    query = query.order_by(Cliente.nombre)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/{cliente_id}", response_model=ClienteResponse)
async def obtener_cliente(
    cliente_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Cliente).where(Cliente.id == cliente_id, Cliente.negocio_id == current_user.negocio_id)
    )
    cliente = result.scalar_one_or_none()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    return cliente


@router.patch("/{cliente_id}", response_model=ClienteResponse)
async def actualizar_cliente(
    cliente_id: UUID,
    data: ClienteUpdate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Cliente).where(Cliente.id == cliente_id, Cliente.negocio_id == current_user.negocio_id)
    )
    cliente = result.scalar_one_or_none()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")

    cambios = data.model_dump(exclude_none=True)
    if "celular" in cambios:
        otro = await _cliente_con_celular(db, current_user.negocio_id, cambios["celular"], excluir_id=cliente.id)
        if otro:
            raise HTTPException(status_code=400, detail=f"Ya existe un cliente con ese celular: {otro.nombre}")
    for field, value in cambios.items():
        setattr(cliente, field, value)

    await db.commit()
    await db.refresh(cliente)
    # [v2.1] Los demás celulares del negocio también ven el cambio.
    await notificar_negocio(current_user.negocio_id, "cliente_actualizado", {"cliente_id": str(cliente.id)})
    return cliente


@router.get("/{cliente_id}/movimientos", response_model=list[MovimientoResponse])
async def historial_movimientos(
    cliente_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(MovimientoCliente)
        .where(
            MovimientoCliente.cliente_id == cliente_id,
            MovimientoCliente.negocio_id == current_user.negocio_id,
            MovimientoCliente.eliminado == False,
        )
        .order_by(MovimientoCliente.created_at.desc())
        .limit(200)
    )
    return result.scalars().all()


@router.delete("/{cliente_id}/movimientos/{movimiento_id}", status_code=204)
async def eliminar_movimiento(
    cliente_id: UUID,
    movimiento_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Elimina (soft-delete) un movimiento individual y ajusta el saldo del cliente.
    FIADO eliminado → saldo baja. PAGO eliminado → saldo sube.
    Si el FIADO estaba vinculado a un producto, se le devuelve el stock descontado.
    """
    result = await db.execute(
        select(MovimientoCliente).where(
            MovimientoCliente.id == movimiento_id,
            MovimientoCliente.cliente_id == cliente_id,
            MovimientoCliente.negocio_id == current_user.negocio_id,
            MovimientoCliente.eliminado == False,
        )
    )
    mov = result.scalar_one_or_none()
    if not mov:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado")

    # Ajustar saldo del cliente (inverso del movimiento original)
    result2 = await db.execute(
        select(Cliente).where(Cliente.id == cliente_id, Cliente.negocio_id == current_user.negocio_id)
    )
    cliente = result2.scalar_one_or_none()
    if cliente:
        if mov.tipo == TipoMovimiento.FIADO:
            cliente.saldo = float(cliente.saldo) - float(mov.monto)
        else:  # PAGO
            cliente.saldo = float(cliente.saldo) + float(mov.monto)

    # Revertir stock si el fiado estaba vinculado a un producto
    if mov.tipo == TipoMovimiento.FIADO and mov.producto_id and mov.cantidad:
        prod_result = await db.execute(
            select(Producto).where(Producto.id == mov.producto_id)
        )
        producto = prod_result.scalar_one_or_none()
        if producto:
            nuevo_stock = producto.stock_actual + float(mov.cantidad)
            producto.stock_actual = nuevo_stock
            kardex = MovimientoKardex(
                negocio_id=current_user.negocio_id,
                producto_id=producto.id,
                usuario_id=current_user.id,
                tipo=TipoKardex.DEVOLUCION_VENTA,
                cantidad=float(mov.cantidad),
                costo_unitario=float(producto.costo_promedio),
                saldo_resultante=nuevo_stock,
                referencia_tipo="FIADO",
                referencia_id=mov.id,
                descripcion="Reversión fiado eliminado",
            )
            db.add(kardex)

    mov.eliminado = True
    await db.commit()


@router.post(
    "/{cliente_id}/movimientos",
    response_model=MovimientoResponse,
    status_code=201,
    dependencies=[Depends(verificar_limite_operacion)],
)
async def registrar_movimiento(
    cliente_id: UUID,
    data: MovimientoCreate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    REGLA: nunca registrar sin cliente seleccionado (cliente_id en URL garantiza esto).

    Si es FIADO y viene vinculado a un producto real del inventario
    (producto_id + cantidad), se descuenta el stock automáticamente — un
    fiado consume producto igual que una venta al contado. Esto NO bloquea
    el registro si el producto no existe en inventario o no se envió
    producto_id: el vendedor debe poder fiar cualquier cosa igual, sin
    depender de que esté cargada en el inventario. El stock puede quedar
    en negativo (no se valida stock suficiente).
    """
    # [v2.2] FOR UPDATE: dos cobros a la vez desde dos celulares no pueden pasar de la deuda
    result = await db.execute(
        select(Cliente).where(Cliente.id == cliente_id, Cliente.negocio_id == current_user.negocio_id)
        .with_for_update()
    )
    cliente = result.scalar_one_or_none()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")

    if data.monto <= 0:
        raise HTTPException(status_code=400, detail="El monto debe ser mayor a 0")

    saldo_anterior = float(cliente.saldo)
    # [v2.2] La bodega no puede quedar debiéndole al cliente: el cobro no pasa de la deuda
    if data.tipo == TipoMovimiento.PAGO:
        deuda = round(max(saldo_anterior, 0), 2)
        if deuda <= 0:
            raise HTTPException(400, "Este cliente no tiene deuda pendiente.")
        if round(data.monto, 2) > deuda:
            raise HTTPException(400, f"El pago (S/{data.monto:.2f}) es mayor que la deuda (S/{deuda:.2f}). "
                                     f"Puedes cobrar como máximo S/{deuda:.2f}.")
    if data.tipo == TipoMovimiento.FIADO:
        nuevo_saldo = saldo_anterior + data.monto
    else:  # PAGO
        nuevo_saldo = saldo_anterior - data.monto

    cliente.saldo = nuevo_saldo

    # Solo FIADO consume stock (un PAGO es solo abono de deuda, no vende nada)
    producto_id = data.producto_id if data.tipo == TipoMovimiento.FIADO else None
    producto = None
    if producto_id:
        # [v2.1] El producto se busca ANTES de guardar el movimiento y solo dentro
        # del negocio: si no es suyo (o no existe), el fiado se registra igual
        # pero SIN vínculo a producto — antes guardaba el producto_id de otro
        # negocio en el movimiento (lo detectó tests/test_aislamiento_v2.py).
        producto = await db.scalar(select(Producto).where(
            Producto.id == producto_id,
            Producto.negocio_id == current_user.negocio_id,
        ))
        if not producto:
            producto_id = None
        elif producto.precio_pendiente:  # [v2.2] producto de una compra aún sin precio de venta
            raise HTTPException(409, f"\"{producto.nombre}\" todavía no tiene precio de venta. "
                                     "Pídele al administrador que lo ponga en Inventario → Productos sin precio.")
    cantidad = data.cantidad if producto_id else None

    movimiento = MovimientoCliente(
        cliente_id=cliente_id,
        negocio_id=current_user.negocio_id,
        tipo=data.tipo,
        descripcion=data.descripcion,
        monto=data.monto,
        saldo_anterior=saldo_anterior,
        saldo_resultante=nuevo_saldo,
        transcripcion_voz=data.transcripcion_voz,
        producto_id=producto_id,
        cantidad=cantidad,
        metodo_pago=data.metodo_pago if data.tipo == TipoMovimiento.PAGO else None,   # [v2.2]
        referencia=data.referencia if data.tipo == TipoMovimiento.PAGO else None,
    )
    db.add(movimiento)
    await db.flush()

    if producto_id and cantidad:
        if producto:
            nuevo_stock = producto.stock_actual - cantidad
            producto.stock_actual = nuevo_stock
            kardex = MovimientoKardex(
                negocio_id=current_user.negocio_id,
                producto_id=producto.id,
                usuario_id=current_user.id,
                tipo=TipoKardex.SALIDA_VENTA,
                cantidad=cantidad,
                costo_unitario=float(producto.costo_promedio),
                saldo_resultante=nuevo_stock,
                referencia_tipo="FIADO",
                referencia_id=movimiento.id,
                descripcion=f"Fiado a {cliente.nombre}",
            )
            db.add(kardex)

    await db.commit()
    await db.refresh(movimiento)

    # Registrar operación para control de límites
    await registrar_operacion(current_user.negocio_id, db)

    await notificar_negocio(current_user.negocio_id, "movimiento_cliente_creado", {"cliente_id": str(cliente_id)})

    return movimiento


@router.post(
    "/{cliente_id}/cobro",
    response_model=list[MovimientoResponse],
    status_code=201,
    dependencies=[Depends(verificar_limite_operacion)],
)
async def registrar_cobro(
    cliente_id: UUID,
    data: CobroCreate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """[v2.2] Cobro de deuda con uno o varios métodos, como el pago de una venta
    (ej. Efectivo 20 + Yape 10). Cada parte queda como un PAGO con su método, unidas por
    grupo_pago. Todo o nada; la suma no puede pasar de la deuda."""
    import uuid as _uuid

    cliente = (await db.execute(
        select(Cliente).where(Cliente.id == cliente_id, Cliente.negocio_id == current_user.negocio_id)
        .with_for_update())).scalar_one_or_none()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    total = round(sum(p.monto for p in data.pagos), 2)
    deuda = round(max(float(cliente.saldo), 0), 2)
    if deuda <= 0:
        raise HTTPException(400, "Este cliente no tiene deuda pendiente.")
    if total > deuda:
        raise HTTPException(400, f"El pago (S/{total:.2f}) es mayor que la deuda (S/{deuda:.2f}). "
                                 f"Puedes cobrar como máximo S/{deuda:.2f}.")
    grupo = _uuid.uuid4() if len(data.pagos) > 1 else None
    saldo = float(cliente.saldo)
    movimientos = []
    for parte in data.pagos:
        nuevo = round(saldo - parte.monto, 2)
        mov = MovimientoCliente(
            cliente_id=cliente_id, negocio_id=current_user.negocio_id, tipo=TipoMovimiento.PAGO,
            descripcion=data.descripcion, monto=round(parte.monto, 2), saldo_anterior=saldo,
            saldo_resultante=nuevo, transcripcion_voz=data.transcripcion_voz,
            metodo_pago=parte.metodo, referencia=(parte.referencia or None), grupo_pago=grupo)
        db.add(mov)
        movimientos.append(mov)
        saldo = nuevo
    cliente.saldo = saldo
    await db.commit()
    for mov in movimientos:
        await db.refresh(mov)
    await registrar_operacion(current_user.negocio_id, db)
    await notificar_negocio(current_user.negocio_id, "movimiento_cliente_creado", {"cliente_id": str(cliente_id)})
    return movimientos


@router.post("/voz/interpretar", response_model=VozInterpretado)
async def interpretar_voz(
    data: VozRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Transcribe y/o interpreta audio/texto sin guardar nada. El usuario confirma antes de guardar.
    [v2.2] Reconoce los productos del inventario: si no se dice el precio, usa el precio de venta."""
    import base64
    import binascii

    from app.services import voz_ventas
    from app.services.voz_service import error_voz_http

    if not data.texto and not data.audio_base64:
        raise HTTPException(400, "Debes enviar texto o audio")
    audio = None
    if data.audio_base64 and not data.texto:
        try:
            audio = base64.b64decode(data.audio_base64.split(",")[-1])
        except (binascii.Error, ValueError):
            raise HTTPException(400, "El audio no es válido") from None
    try:
        resultado = await voz_ventas.procesar_fiado(db, current_user, audio, data.texto)
    except HTTPException:
        raise
    except Exception as e:
        raise error_voz_http(e) from None  # [v2.1] mensaje claro (sin saldo, clave inválida...)

    if resultado.get("error"):
        raise HTTPException(status_code=422, detail=resultado["error"])
    return VozInterpretado(items=[ItemVoz(**i) for i in resultado.get("items", [])],
                           transcripcion=resultado.get("transcripcion", "") or "")


@router.delete("/{cliente_id}", status_code=204)
async def eliminar_cliente(
    cliente_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete: marca el cliente como INACTIVO."""
    result = await db.execute(
        select(Cliente).where(Cliente.id == cliente_id, Cliente.negocio_id == current_user.negocio_id)
    )
    cliente = result.scalar_one_or_none()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    cliente.estado = EstadoCliente.INACTIVO
    await db.commit()


@router.get("/{cliente_id}/reporte-pdf")
async def reporte_pdf(
    cliente_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    try:
        pdf_bytes = await generar_pdf_cliente(cliente_id, current_user.negocio_id, db)
    except ValueError:
        # [v2.1] Cliente inexistente o de OTRO negocio: antes salía 500 (error no
        # manejado); ahora 404, igual que el resto de rutas de clientes.
        raise HTTPException(status_code=404, detail="Cliente no encontrado") from None
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=reporte_{cliente_id}.pdf"},
    )
