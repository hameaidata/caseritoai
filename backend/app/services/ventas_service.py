"""[v2.2] Ventas: pago dividido (con fiado parcial), correcciones y anulación.

Reglas (definidas con el dueño):
- Una venta se paga con 1 a 4 métodos (EFECTIVO, YAPE, PLIN, IZIPAY, TARJETA, FIADO).
  Las partes suman exactamente el total. La parte FIADO exige cliente y le crea la deuda.
- Corregir (pago o productos): el administrador siempre; el empleado solo ventas del
  mismo día y sin cambiar precios ni descuentos. Motivo opcional.
- Anular: solo el administrador, con motivo. El empleado puede solicitarla y el
  administrador la aprueba (anula) o la rechaza.
- Todo queda en cambios_venta y se avisa al administrador en tiempo real.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import delete, select

from app.models.cliente import Cliente, MovimientoCliente, TipoMovimiento
from app.models.inventario import MovimientoKardex, Producto, TipoKardex
from app.models.usuario import Usuario
from app.models.venta import (CambioVenta, DetalleVenta, EstadoVenta, MetodoPago, PagoVenta, TipoPago,
                              Venta)

TZ = ZoneInfo("America/Lima")
CENT = Decimal("0.01")
NOMBRE_METODO = {"EFECTIVO": "Efectivo", "YAPE": "Yape", "PLIN": "Plin", "IZIPAY": "Izipay",
                 "TARJETA": "Tarjeta", "FIADO": "Fiado", "MIXTO": "Mixto"}


def d2(x) -> Decimal:
    return Decimal(str(x or 0)).quantize(CENT)


def fecha_lima(dt: datetime) -> "datetime.date":
    return dt.astimezone(TZ).date()


def puede_corregir(usuario: Usuario, venta: Venta) -> bool:
    if venta.estado != EstadoVenta.ACTIVA:
        return False
    if usuario.es_admin:
        return True
    return fecha_lima(venta.created_at) == datetime.now(TZ).date()


def exigir_corregir(usuario: Usuario, venta: Venta) -> None:
    if venta.estado != EstadoVenta.ACTIVA:
        raise HTTPException(409, "Esta venta está anulada")
    if not puede_corregir(usuario, venta):
        raise HTTPException(403, "Solo puedes corregir ventas de hoy. Para ventas anteriores pídeselo al administrador.")


# ── Pagos ────────────────────────────────────────────────────────────────────

def pagos_legacy(tipo_pago: TipoPago, metodo: MetodoPago | None, total: Decimal) -> list[dict]:
    """Versión anterior de la app: un solo método (o todo al fiado)."""
    if tipo_pago == TipoPago.CREDITO:
        return [{"metodo": "FIADO", "monto": total, "referencia": None}]
    if not metodo:
        raise HTTPException(400, "Venta al contado requiere método de pago")
    return [{"metodo": metodo.value, "monto": total, "referencia": None}]


def validar_pagos(pagos: list, total: Decimal) -> list[dict]:
    """Une partes del mismo método y exige que sumen el total."""
    if not pagos:
        raise HTTPException(400, "Indica cómo se pagó la venta")
    unidos: dict[str, dict] = {}
    for p in pagos:
        metodo = p["metodo"] if isinstance(p, dict) else p.metodo
        monto = d2(p["monto"] if isinstance(p, dict) else p.monto)
        ref = (p.get("referencia") if isinstance(p, dict) else p.referencia) or None
        if metodo == "MIXTO":
            raise HTTPException(422, "Indica cuánto se pagó con cada método")
        if metodo in unidos:
            unidos[metodo]["monto"] += monto
        else:
            unidos[metodo] = {"metodo": metodo, "monto": monto, "referencia": ref}
    suma = sum(p["monto"] for p in unidos.values())
    if abs(suma - d2(total)) > CENT:
        raise HTTPException(422, f"Los pagos suman {suma} y la venta es de {d2(total)}. Deben ser iguales.")
    return list(unidos.values())


async def aplicar_pagos(db, usuario, venta: Venta, pagos: list[dict], cliente_id: UUID | None) -> None:
    """Guarda las partes del pago, recalcula tipo/método de la venta y sincroniza el fiado
    del cliente (crea, ajusta por la diferencia o elimina)."""
    fiado_monto = sum((p["monto"] for p in pagos if p["metodo"] == "FIADO"), Decimal(0))
    otros = [p["metodo"] for p in pagos if p["metodo"] != "FIADO"]
    cliente_id = cliente_id or venta.cliente_id
    if fiado_monto > 0 and not cliente_id:
        raise HTTPException(400, "Venta a crédito requiere seleccionar un cliente")
    cliente = None
    if cliente_id:
        cliente = (await db.execute(select(Cliente).where(Cliente.id == cliente_id,
                                                          Cliente.negocio_id == usuario.negocio_id))).scalar_one_or_none()
        if not cliente:
            raise HTTPException(404, "Cliente no encontrado")

    # Fiado actual de la venta
    actual = None
    if venta.movimiento_fiado_id:
        actual = (await db.execute(select(MovimientoCliente).where(
            MovimientoCliente.id == venta.movimiento_fiado_id))).scalar_one_or_none()
        if actual is not None and actual.eliminado:
            actual = None
    if actual is not None and (fiado_monto <= 0 or actual.cliente_id != (cliente.id if cliente else None)):
        anterior = (await db.execute(select(Cliente).where(Cliente.id == actual.cliente_id))).scalar_one_or_none()
        if anterior:
            anterior.saldo = d2(anterior.saldo) - d2(actual.monto)
        actual.eliminado = True
        venta.movimiento_fiado_id = None
        actual = None
    if fiado_monto > 0:
        if actual is not None:
            diferencia = fiado_monto - d2(actual.monto)
            if diferencia:
                cliente.saldo = d2(cliente.saldo) + diferencia
                actual.monto = fiado_monto
                actual.saldo_resultante = d2(actual.saldo_anterior) + fiado_monto
        else:
            saldo_ant = d2(cliente.saldo)
            mov = MovimientoCliente(
                cliente_id=cliente.id, negocio_id=usuario.negocio_id, tipo=TipoMovimiento.FIADO,
                descripcion=(f"Venta {venta.codigo}" + (f" — {venta.notas}" if venta.notas else ""))[:500],
                monto=fiado_monto, saldo_anterior=saldo_ant, saldo_resultante=saldo_ant + fiado_monto)
            db.add(mov)
            cliente.saldo = saldo_ant + fiado_monto
            await db.flush()
            venta.movimiento_fiado_id = mov.id

    await db.execute(delete(PagoVenta).where(PagoVenta.venta_id == venta.id))
    for p in pagos:
        db.add(PagoVenta(negocio_id=usuario.negocio_id, venta_id=venta.id, metodo=p["metodo"],
                         monto=p["monto"], referencia=p.get("referencia")))
    venta.monto_fiado = fiado_monto
    if cliente is not None:
        venta.cliente_id = cliente.id
    if not otros:
        venta.tipo_pago, venta.metodo_pago = TipoPago.CREDITO, None
    else:
        venta.tipo_pago = TipoPago.CONTADO
        venta.metodo_pago = MetodoPago(otros[0]) if len(otros) == 1 and fiado_monto <= 0 else MetodoPago.MIXTO


# ── Historial ────────────────────────────────────────────────────────────────

async def foto(db, venta: Venta) -> dict:
    detalles = (await db.execute(select(DetalleVenta).where(DetalleVenta.venta_id == venta.id))).scalars().all()
    pagos = (await db.execute(select(PagoVenta).where(PagoVenta.venta_id == venta.id))).scalars().all()
    return {"total": float(venta.total),
            "productos": [{"descripcion": d.descripcion, "cantidad": float(d.cantidad),
                           "precio": float(d.precio_unitario), "descuento": float(d.descuento or 0)} for d in detalles],
            "pagos": [{"metodo": p.metodo, "monto": float(p.monto)} for p in pagos]}


def resumen_pagos(f: dict) -> str:
    return " + ".join(f"{NOMBRE_METODO.get(p['metodo'], p['metodo'])} {p['monto']:.2f}" for p in f.get("pagos", [])) or "—"


async def registrar_cambio(db, usuario, venta: Venta, tipo: str, motivo: str | None, antes: dict | None,
                           despues: dict | None) -> None:
    db.add(CambioVenta(negocio_id=usuario.negocio_id, venta_id=venta.id, usuario_id=usuario.id, tipo=tipo,
                       motivo=(motivo or "").strip()[:300] or None,
                       antes=json.dumps(antes, ensure_ascii=False) if antes else None,
                       despues=json.dumps(despues, ensure_ascii=False) if despues else None))


async def avisar_admin(negocio_id, evento: str, data: dict) -> None:
    from app.services.realtime_service import notificar_negocio
    await notificar_negocio(negocio_id, evento, data)


# ── Correcciones ─────────────────────────────────────────────────────────────

async def corregir_pago(db, usuario, venta: Venta, pagos_in, cliente_id, motivo) -> None:
    exigir_corregir(usuario, venta)
    antes = await foto(db, venta)
    pagos = validar_pagos(pagos_in, d2(venta.total))
    await aplicar_pagos(db, usuario, venta, pagos, cliente_id)
    venta.corregida = True
    await db.flush()
    despues = await foto(db, venta)
    await registrar_cambio(db, usuario, venta, "PAGO", motivo, antes, despues)
    codigo, nombre = venta.codigo, usuario.nombre
    await db.commit()
    await avisar_admin(usuario.negocio_id, "venta_corregida", {
        "codigo": codigo, "usuario": nombre, "detalle": f"{resumen_pagos(antes)} → {resumen_pagos(despues)}"})


async def corregir_productos(db, usuario, venta: Venta, detalles_in, pagos_in, cliente_id, motivo) -> None:
    exigir_corregir(usuario, venta)
    antes = await foto(db, venta)
    viejos = (await db.execute(select(DetalleVenta).where(DetalleVenta.venta_id == venta.id))).scalars().all()

    # El empleado no cambia precios ni descuentos: precio del producto (o el de la venta
    # original si el producto ya estaba) y líneas sin producto iguales a las originales.
    precio_original = {d.producto_id: d2(d.precio_unitario) for d in viejos if d.producto_id}
    libres_original = {(d.descripcion.strip().lower(), d2(d.precio_unitario)) for d in viejos if not d.producto_id}
    productos: dict[UUID, Producto] = {}
    for d in detalles_in:
        if d.producto_id and d.producto_id not in productos:
            p = (await db.execute(select(Producto).where(Producto.id == d.producto_id,
                                                         Producto.negocio_id == usuario.negocio_id)
                                  .with_for_update())).scalar_one_or_none()
            if not p:
                raise HTTPException(404, "Producto no encontrado")
            if p.precio_pendiente and d.producto_id not in precio_original:
                raise HTTPException(409, f"\"{p.nombre}\" todavía no tiene precio de venta.")
            productos[d.producto_id] = p
        if not usuario.es_admin:
            if d2(d.descuento):
                raise HTTPException(403, "Solo el administrador puede poner descuentos")
            if d.producto_id:
                permitido = {d2(productos[d.producto_id].precio_venta), precio_original.get(d.producto_id)}
                if d2(d.precio_unitario) not in permitido:
                    raise HTTPException(403, f"Solo el administrador puede cambiar el precio de \"{d.descripcion}\"")
            elif (d.descripcion.strip().lower(), d2(d.precio_unitario)) not in libres_original:
                raise HTTPException(403, "Solo el administrador puede agregar productos sin catálogo o cambiar su precio")

    # Stock: solo la diferencia por producto
    antes_cant: dict[UUID, Decimal] = {}
    costo_previo: dict[UUID, float] = {}
    for d in viejos:
        if d.producto_id:
            antes_cant[d.producto_id] = antes_cant.get(d.producto_id, Decimal(0)) + Decimal(str(d.cantidad))
            costo_previo[d.producto_id] = float(d.costo_unitario or 0)
    despues_cant: dict[UUID, Decimal] = {}
    for d in detalles_in:
        if d.producto_id:
            despues_cant[d.producto_id] = despues_cant.get(d.producto_id, Decimal(0)) + Decimal(str(d.cantidad))
    for pid in set(antes_cant) | set(despues_cant):
        dif = despues_cant.get(pid, Decimal(0)) - antes_cant.get(pid, Decimal(0))
        if not dif:
            continue
        p = productos.get(pid) or (await db.execute(select(Producto).where(Producto.id == pid).with_for_update())).scalar_one_or_none()
        if not p:
            continue
        p.stock_actual = float(p.stock_actual or 0) - float(dif)
        db.add(MovimientoKardex(
            negocio_id=usuario.negocio_id, producto_id=p.id, usuario_id=usuario.id,
            tipo=TipoKardex.SALIDA_VENTA if dif > 0 else TipoKardex.DEVOLUCION_VENTA,
            cantidad=abs(float(dif)), costo_unitario=costo_previo.get(pid, float(p.costo_promedio or 0)),
            precio_unitario=float(next((x.precio_unitario for x in detalles_in if x.producto_id == pid), 0)),
            saldo_resultante=p.stock_actual, referencia_tipo="VENTA", referencia_id=venta.id,
            descripcion=f"Corrección {venta.codigo}"))

    await db.execute(delete(DetalleVenta).where(DetalleVenta.venta_id == venta.id))
    subtotal = Decimal(0)
    for d in detalles_in:
        sub = d2(Decimal(str(d.cantidad)) * Decimal(str(d.precio_unitario)) - Decimal(str(d.descuento or 0)))
        subtotal += sub
        p = productos.get(d.producto_id) if d.producto_id else None
        db.add(DetalleVenta(venta_id=venta.id, negocio_id=usuario.negocio_id, producto_id=d.producto_id,
                            descripcion=d.descripcion, cantidad=d.cantidad, precio_unitario=d.precio_unitario,
                            descuento=d.descuento, subtotal=sub,
                            costo_unitario=costo_previo.get(d.producto_id, float(p.costo_promedio or 0) if p else 0)))
    venta.subtotal = subtotal
    venta.total = d2(subtotal + d2(venta.igv))
    pagos = validar_pagos(pagos_in, d2(venta.total))
    await aplicar_pagos(db, usuario, venta, pagos, cliente_id)
    venta.corregida = True
    await db.flush()
    despues = await foto(db, venta)
    await registrar_cambio(db, usuario, venta, "PRODUCTOS", motivo, antes, despues)
    codigo, nombre = venta.codigo, usuario.nombre
    await db.commit()
    await avisar_admin(usuario.negocio_id, "venta_corregida", {
        "codigo": codigo, "usuario": nombre,
        "detalle": f"productos · total {antes['total']:.2f} → {despues['total']:.2f}"})


# ── Anulación ────────────────────────────────────────────────────────────────

async def anular(db, usuario, venta: Venta, motivo: str) -> None:
    """Solo el administrador (se valida en el endpoint). Devuelve el stock y revierte el fiado."""
    if venta.estado != EstadoVenta.ACTIVA:
        raise HTTPException(404, "Venta no encontrada o ya anulada")
    antes = await foto(db, venta)
    for det in (await db.execute(select(DetalleVenta).where(DetalleVenta.venta_id == venta.id))).scalars().all():
        if not det.producto_id:
            continue
        p = (await db.execute(select(Producto).where(Producto.id == det.producto_id).with_for_update())).scalar_one_or_none()
        if p:
            p.stock_actual = float(p.stock_actual or 0) + float(det.cantidad)
            db.add(MovimientoKardex(
                negocio_id=usuario.negocio_id, producto_id=p.id, usuario_id=usuario.id,
                tipo=TipoKardex.DEVOLUCION_VENTA, cantidad=float(det.cantidad),
                costo_unitario=float(det.costo_unitario), saldo_resultante=p.stock_actual,
                referencia_tipo="VENTA", referencia_id=venta.id, descripcion=f"Anulación {venta.codigo}"))
    if venta.movimiento_fiado_id:
        fiado = (await db.execute(select(MovimientoCliente).where(
            MovimientoCliente.id == venta.movimiento_fiado_id))).scalar_one_or_none()
        if fiado and not fiado.eliminado:
            fiado.eliminado = True
            cli = (await db.execute(select(Cliente).where(Cliente.id == fiado.cliente_id))).scalar_one_or_none()
            if cli:
                cli.saldo = d2(cli.saldo) - d2(fiado.monto)
    venta.estado = EstadoVenta.ANULADA
    venta.anulada_por, venta.anulada_at = usuario.id, datetime.now(timezone.utc)
    venta.anulacion_motivo = motivo.strip()[:300]
    await registrar_cambio(db, usuario, venta, "ANULACION", motivo, antes, None)
    await db.commit()


async def solicitar_anulacion(db, usuario, venta: Venta, motivo: str) -> None:
    if venta.estado != EstadoVenta.ACTIVA:
        raise HTTPException(409, "Esta venta ya está anulada")
    if venta.anulacion_solicitada_at:
        raise HTTPException(409, "Ya se pidió anular esta venta. El administrador la revisará.")
    venta.anulacion_solicitada_at = datetime.now(timezone.utc)
    venta.anulacion_solicitada_por = usuario.id
    venta.anulacion_motivo = motivo.strip()[:300]
    await registrar_cambio(db, usuario, venta, "SOLICITUD_ANULACION", motivo, None, None)
    codigo, total, nombre = venta.codigo, float(venta.total), usuario.nombre
    await db.commit()
    await avisar_admin(usuario.negocio_id, "anulacion_solicitada", {
        "codigo": codigo, "usuario": nombre, "motivo": motivo, "total": total})


async def rechazar_anulacion(db, usuario, venta: Venta, motivo: str | None) -> None:
    if not venta.anulacion_solicitada_at:
        raise HTTPException(409, "Esta venta no tiene una solicitud de anulación")
    venta.anulacion_solicitada_at = None
    venta.anulacion_solicitada_por = None
    venta.anulacion_motivo = None
    await registrar_cambio(db, usuario, venta, "RECHAZO_ANULACION", motivo, None, None)
    await db.commit()
