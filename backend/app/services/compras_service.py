"""[v2.2] Compras a proveedores y cuentas por pagar.

Una COMPRA es el comprobante del proveedor (boleta, factura…): sube la deuda
con el proveedor y, si trae líneas reconocidas, el stock, el costo promedio y
el kárdex (con su proveedor y comprobante). Un PAGO baja la deuda y se aplica a
una compra elegida o a las más antiguas (FIFO); una compra al CONTADO genera su
propio pago. Todo en la moneda del país del negocio; un comprobante en dólares
guarda su total original y el tipo de cambio.

Todas las vías de ingreso (formulario, Excel, voz, XML, foto/PDF) terminan en
registrar_compra / registrar_pago, así que las reglas son las mismas.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.configuracion import ConfiguracionNegocio
from app.models.inventario import HistorialPrecio, MovimientoKardex, Producto, TipoKardex, UnidadMedida
from app.models.negocio import Negocio
from app.models.proveedor import (AplicacionPago, DetalleCompra, MovimientoProveedor, ProductoProveedor,
                                  Proveedor, TipoMovimientoProveedor)
from app.schemas.compras import (AlertaPago, AplicacionResponse, BorradorCompra, CompraCreate, CompraResponse,
                                 ConfigCompras, CuentasPorPagar, EstadoCuenta, LineaCompra, LineaResponse,
                                 MovimientoEstadoCuenta, PagoCreate, PagoResponse, Pendientes, ResumenProveedor)
from app.services import paises
from app.services.identidad_fiscal import etiqueta, validar_id_fiscal

COMPRA, PAGO = TipoMovimientoProveedor.COMPRA, TipoMovimientoProveedor.PAGO
CENT = Decimal("0.01")
TZ = ZoneInfo("America/Lima")
DIAS_ALERTA = 3


def hoy() -> date:
    return datetime.now(TZ).date()


def d2(x) -> Decimal:
    return Decimal(str(x or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def normalizar_serie_numero(serie: str | None, numero: str | None) -> tuple[str | None, str | None]:
    """'bo02', '001929' → ('BO02', '1929'); 'BO02-001929' en serie también vale."""
    serie = (serie or "").strip().upper() or None
    numero = (numero or "").strip().upper() or None
    if serie and not numero and "-" in serie:
        serie, numero = serie.rsplit("-", 1)
    if numero:
        numero = re.sub(r"[\s.]", "", numero)
        numero = numero.lstrip("0") or "0" if numero.isdigit() else numero
    if serie:
        serie = re.sub(r"\s", "", serie)[:10]
    return serie or None, (numero[:20] if numero else None)


async def comprobante_existente(db, proveedor_id, serie: str | None, numero: str | None) -> MovimientoProveedor | None:
    """[v2.2] Compra no anulada del proveedor con la misma serie-número (sin importar si es
    boleta, factura u otro). Sin serie, se compara solo el número."""
    serie, numero = normalizar_serie_numero(serie, numero)
    if not proveedor_id or not numero:
        return None
    q = select(MovimientoProveedor).where(
        MovimientoProveedor.proveedor_id == proveedor_id, MovimientoProveedor.tipo == COMPRA,
        MovimientoProveedor.numero == numero, MovimientoProveedor.eliminado == False)  # noqa: E712
    q = q.where(MovimientoProveedor.serie == serie) if serie else q.where(MovimientoProveedor.serie.is_(None))
    return (await db.execute(q.limit(1))).scalar_one_or_none()


def texto_comprobante(m: MovimientoProveedor) -> str:
    if m.serie and m.numero:
        return f"{m.serie}-{m.numero}"
    return m.numero or m.numero_comprobante or "Sin comprobante"


def _norm(t: str | None) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


async def pais_negocio(db: AsyncSession, negocio_id: UUID) -> str:
    """[v2.2] Solo Perú por ahora: cualquier otro valor guardado se trata como Perú."""
    return paises.config(None).codigo


# ── Proveedor ────────────────────────────────────────────────────────────────

async def _siguiente_codigo(db: AsyncSession, negocio_id: UUID) -> str:
    ultimo = (await db.execute(select(Proveedor.codigo).where(Proveedor.negocio_id == negocio_id)
                               .order_by(Proveedor.codigo.desc()).limit(1))).scalar_one_or_none()
    try:
        n = int(ultimo.split("-")[1]) + 1 if ultimo else 1
    except (IndexError, ValueError):
        n = (await db.execute(select(func.count()).select_from(Proveedor)
                              .where(Proveedor.negocio_id == negocio_id))).scalar_one() + 1
    return f"PROV-{n:06d}"


def validar_ruc_proveedor(ruc: str | None, pais: str) -> str | None:
    if not (ruc or "").strip():
        return None
    try:
        return validar_id_fiscal(ruc, pais)[0]
    except ValueError as e:
        raise HTTPException(422, f"Proveedor: {e}") from None


async def buscar_proveedor(db, negocio_id, pais, ruc: str | None, nombre: str | None) -> Proveedor | None:
    if ruc:
        try:
            normal = validar_id_fiscal(ruc, pais)[0]
        except ValueError:
            normal = re.sub(r"[\s.]", "", ruc).upper()
        p = (await db.execute(select(Proveedor).where(Proveedor.negocio_id == negocio_id, Proveedor.ruc == normal)
                              .order_by(Proveedor.activo.desc()).limit(1))).scalar_one_or_none()
        if p:
            return p
    if nombre:
        nombres = (await db.execute(select(Proveedor).where(Proveedor.negocio_id == negocio_id,
                                                            Proveedor.activo == True))).scalars().all()  # noqa: E712
        objetivo = _norm(nombre)
        for p in nombres:
            if _norm(p.nombre) == objetivo or (p.nombre_comercial and _norm(p.nombre_comercial) == objetivo):
                return p
        cand = difflib.get_close_matches(objetivo, [_norm(p.nombre) for p in nombres], n=1, cutoff=0.85)
        if cand:
            return next(p for p in nombres if _norm(p.nombre) == cand[0])
    return None


async def resolver_proveedor(db, usuario, pais, proveedor_id, ref) -> Proveedor:
    if proveedor_id:
        p = (await db.execute(select(Proveedor).where(Proveedor.id == proveedor_id,
                                                      Proveedor.negocio_id == usuario.negocio_id))).scalar_one_or_none()
        if not p:
            raise HTTPException(404, "Proveedor no encontrado")
        return p
    if not ref:
        raise HTTPException(422, "Indica el proveedor")
    ruc = validar_ruc_proveedor(ref.ruc, pais)
    p = await buscar_proveedor(db, usuario.negocio_id, pais, ruc, ref.nombre)
    if p:
        if not p.activo:
            p.activo = True
        if ruc and not p.ruc:
            p.ruc = ruc
        return p
    p = Proveedor(negocio_id=usuario.negocio_id, codigo=await _siguiente_codigo(db, usuario.negocio_id),
                  nombre=ref.nombre.strip()[:200], ruc=ruc, direccion=(ref.direccion or None), saldo=0)
    db.add(p)
    await db.flush()
    return p


# ── Productos: reconocer las líneas del proveedor ───────────────────────────

async def sugerir_producto(db, negocio_id, proveedor_id, codigo: str | None, descripcion: str | None,
                           productos: list[Producto] | None = None) -> UUID | None:
    if proveedor_id and codigo:
        pid = (await db.execute(select(ProductoProveedor.producto_id).where(
            ProductoProveedor.proveedor_id == proveedor_id,
            ProductoProveedor.codigo_proveedor == codigo.strip()))).scalar_one_or_none()
        if pid:
            return pid
    if productos is None:
        productos = (await db.execute(select(Producto).where(Producto.negocio_id == negocio_id,
                                                             Producto.activo == True))).scalars().all()  # noqa: E712
    if codigo:
        for p in productos:
            if p.codigo and p.codigo.strip().upper() == codigo.strip().upper():
                return p.id
    d = _norm(descripcion)
    if not d or d == "-":
        return None
    nombres = {_norm(p.nombre): p.id for p in productos}
    if d in nombres:
        return nombres[d]
    cand = difflib.get_close_matches(d, list(nombres), n=1, cutoff=0.72)
    if cand:
        return nombres[cand[0]]
    # "IDEAL CREMOSITA MZC LAC X 395 GR. PE" ↔ "Leche Ideal Cremosita 395g": palabras en común
    # (medidas unidas, "vitorio" ≈ "vittorio"); se exige la mayoría de las palabras del producto.
    palabras = _palabras(d)
    mejor, puntaje = None, 0.0
    for nombre, pid in nombres.items():
        pw = _palabras(nombre)
        if not pw:
            continue
        iguales = sum(1 for w in pw if w in palabras or any(
            len(w) > 4 and difflib.SequenceMatcher(None, w, x).ratio() >= 0.85 for x in palabras))
        valor = iguales / len(pw)
        if (iguales >= 2 or len(pw) == 1) and valor > puntaje:
            mejor, puntaje = pid, valor
    return mejor if puntaje >= 0.6 else None


_VACIAS = {"de", "del", "la", "el", "los", "las", "con", "sin", "x", "y", "en", "para", "und", "unds", "pe"}
_UNIDAD = {"gr": "g", "grs": "g", "gramos": "g", "g": "g", "kg": "kg", "kilo": "kg", "kilos": "kg", "lt": "l",
           "lts": "l", "litro": "l", "litros": "l", "l": "l", "ml": "ml", "cc": "ml", "oz": "oz"}


def _palabras(t: str) -> set[str]:
    """Palabras útiles con las medidas unidas: "395 gr" / "395GR" → "395g", "5LT" → "5l"."""
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*(gr|grs|gramos|g|kg|kilos?|lts?|litros?|l|ml|cc|oz)\b",
               lambda m: m.group(1).replace(",", ".") + _UNIDAD.get(m.group(2), m.group(2)), t)
    return {w for w in t.split() if w not in _VACIAS and (len(w) > 2 or any(ch.isdigit() for ch in w))}


async def _producto(db, negocio_id, producto_id) -> Producto:
    p = (await db.execute(select(Producto).where(Producto.id == producto_id, Producto.negocio_id == negocio_id)
                          .with_for_update())).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Producto no encontrado en tu inventario")
    return p


async def _entrar_a_stock(db, usuario, compra: MovimientoProveedor, det: DetalleCompra, p: Producto) -> None:
    """Sube el stock, recalcula el costo promedio, escribe el kárdex y guarda la equivalencia."""
    if p.unidad_venta == UnidadMedida.SRV:
        await _equivalencia(db, usuario, compra, det, p)   # servicio: sin stock físico
        return
    stock_ant, costo_ant = float(p.stock_actual or 0), float(p.costo_promedio or 0)
    nuevo = stock_ant + det.cantidad_stock
    costo = float(det.costo_unitario_stock)
    if nuevo > 0:
        p.costo_promedio = round((max(stock_ant, 0) * costo_ant + det.cantidad_stock * costo)
                                 / (max(stock_ant, 0) + det.cantidad_stock), 4)
    p.stock_actual = nuevo
    db.add(MovimientoKardex(
        negocio_id=usuario.negocio_id, producto_id=p.id, usuario_id=usuario.id, tipo=TipoKardex.ENTRADA_COMPRA,
        cantidad=det.cantidad_stock, costo_unitario=costo, saldo_resultante=nuevo,
        referencia_tipo="COMPRA", referencia_id=compra.id, proveedor_id=compra.proveedor_id, compra_id=compra.id,
        descripcion=f"Compra {texto_comprobante(compra)}"[:500]))
    await _equivalencia(db, usuario, compra, det, p)


async def _equivalencia(db, usuario, compra: MovimientoProveedor, det: DetalleCompra, p: Producto) -> None:
    """Código del proveedor → producto y último costo con ese proveedor."""
    costo = float(det.costo_unitario_stock)
    eq = (await db.execute(select(ProductoProveedor).where(ProductoProveedor.proveedor_id == compra.proveedor_id,
                                                           ProductoProveedor.producto_id == p.id))).scalar_one_or_none()
    if not eq:
        eq = ProductoProveedor(negocio_id=usuario.negocio_id, proveedor_id=compra.proveedor_id, producto_id=p.id)
        db.add(eq)
    if det.codigo_proveedor:
        # un código del proveedor apunta a un solo producto
        otros = (await db.execute(select(ProductoProveedor).where(
            ProductoProveedor.proveedor_id == compra.proveedor_id, ProductoProveedor.producto_id != p.id,
            ProductoProveedor.codigo_proveedor == det.codigo_proveedor))).scalars().all()
        for o in otros:
            o.codigo_proveedor = None
        eq.codigo_proveedor = det.codigo_proveedor
    eq.descripcion_proveedor = det.descripcion
    eq.ultimo_costo = costo
    eq.ultima_compra = compra.fecha_emision
    if not p.proveedor_id:
        p.proveedor_id = compra.proveedor_id


# ── [v2.2] Configuración, precios y productos nuevos ─────────────────────────

async def config_compras(db, negocio_id) -> ConfigCompras:
    c = (await db.execute(select(ConfiguracionNegocio).where(
        ConfiguracionNegocio.negocio_id == negocio_id))).scalar_one_or_none()
    if not c:
        return ConfigCompras()
    return ConfigCompras(alerta_perdida=bool(c.compras_alerta_perdida),
                         productos_nuevos=c.compras_productos_nuevos or "BLOQUEADOS",
                         pedir_precio=bool(c.compras_pedir_precio))


async def aplicar_precio(db, usuario, p: Producto, precio, origen: str, compra_id=None) -> bool:
    """Pone el precio de venta (y desbloquea el producto). Devuelve True si cambió algo."""
    nuevo = d2(precio)
    if nuevo <= 0:
        raise HTTPException(422, f"El precio de \"{p.nombre}\" debe ser mayor a 0")
    anterior = d2(p.precio_venta)
    cambio = nuevo != anterior or p.precio_pendiente
    if nuevo != anterior:
        db.add(HistorialPrecio(negocio_id=usuario.negocio_id, producto_id=p.id, usuario_id=usuario.id,
                               compra_id=compra_id, precio_anterior=anterior, precio_nuevo=nuevo,
                               costo_unitario=p.costo_promedio, origen=origen))
        p.precio_venta = nuevo
    p.precio_pendiente = False
    return cambio


_PRESENTACION = {"CAJA": UnidadMedida.CJA, "CJA": UnidadMedida.CJA, "CJ": UnidadMedida.CJA, "PAQUETE": UnidadMedida.PAQ,
                 "PAQ": UnidadMedida.PAQ, "PQT": UnidadMedida.PAQ, "BOLSA": UnidadMedida.BOL, "BOL": UnidadMedida.BOL,
                 "DOCENA": UnidadMedida.DOC, "DOC": UnidadMedida.DOC, "SACO": UnidadMedida.BOL, "FARDO": UnidadMedida.PAQ,
                 "PACA": UnidadMedida.PAQ, "SIXPACK": UnidadMedida.PAQ}


def _unidad_compra(presentacion: str | None, factor: float) -> UnidadMedida:
    if factor == 1:
        return UnidadMedida.UND
    for palabra in re.findall(r"[A-Za-zÁÉÍÓÚáéíóú]+", (presentacion or "").upper()):
        if palabra in _PRESENTACION:
            return _PRESENTACION[palabra]
    return UnidadMedida.CJA


async def _producto_nuevo(db, usuario, compra, l: LineaCompra, factor: float) -> tuple[Producto, bool]:
    """Crea el producto de una línea (bloqueado hasta tener precio). Si ya existe uno con
    el mismo nombre, se usa ese (no se duplican productos). Devuelve (producto, creado)."""
    nombre = re.sub(r"\s+", " ", (l.nombre_producto or l.descripcion or "").strip())[:200]
    if not nombre or nombre == "-":
        raise HTTPException(422, "Escribe el nombre del producto nuevo")
    existentes = (await db.execute(select(Producto).where(Producto.negocio_id == usuario.negocio_id))).scalars().all()
    for p in existentes:
        if _norm(p.nombre) == _norm(nombre):
            if not p.activo:
                p.activo = True
            return await _producto(db, usuario.negocio_id, p.id), False
    p = Producto(negocio_id=usuario.negocio_id, nombre=nombre, unidad_venta=UnidadMedida.UND,
                 unidad_compra=_unidad_compra(l.presentacion, factor), factor_conversion=factor,
                 precio_venta=0, costo_promedio=0, stock_actual=0, stock_minimo=0,
                 proveedor_id=compra.proveedor_id, precio_pendiente=True,
                 codigo=None)
    db.add(p)
    await db.flush()
    return p, True


async def recalcular_estado_inventario(db, compra: MovimientoProveedor) -> None:
    destinos = (await db.execute(select(DetalleCompra.destino).where(
        DetalleCompra.movimiento_id == compra.id))).scalars().all()
    if not destinos:
        if compra.inventario_estado != "NO_APLICA":
            compra.inventario_estado = "PENDIENTE"
    else:
        compra.inventario_estado = "PENDIENTE" if any(d in (None, "PENDIENTE") for d in destinos) else "COMPLETO"


# ── Registrar compra ─────────────────────────────────────────────────────────

def _cerca(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= max(Decimal("0.05"), abs(b) * Decimal("0.01"))


async def registrar_compra(db: AsyncSession, usuario, data: CompraCreate) -> MovimientoProveedor:
    """Valida y guarda (con commit). 409 si el comprobante ya está registrado."""
    pais = await pais_negocio(db, usuario.negocio_id)
    cfg = paises.config(pais)
    if data.tipo_comprobante not in cfg.comprobantes:
        raise HTTPException(422, "Tipo de comprobante no válido para " + paises._ID[cfg.codigo].nombre)
    if data.tipo_comprobante == "NOTA_CREDITO":
        raise HTTPException(422, "La nota de crédito se registra como pago al proveedor (Registrar pago → Nota de crédito)")
    proveedor = await resolver_proveedor(db, usuario, pais, data.proveedor_id, data.proveedor)
    proveedor = (await db.execute(select(Proveedor).where(Proveedor.id == proveedor.id).with_for_update())).scalar_one()

    serie, numero = normalizar_serie_numero(data.serie, data.numero)
    if data.tipo_comprobante in ("FACTURA", "BOLETA") and pais == "PE" and not (serie and numero):
        raise HTTPException(422, "Ingresa la serie y el número del comprobante (ej. F001-123)")
    if numero:
        ya = await comprobante_existente(db, proveedor.id, serie, numero)
        if ya:
            tipo_ya = (ya.tipo_comprobante or "comprobante").replace("_", " ").lower()
            raise HTTPException(409, f"El comprobante {texto_comprobante(ya)} de {proveedor.nombre} ya está registrado "
                                     f"(como {tipo_ya} del {ya.fecha_emision.strftime('%d/%m/%Y') if ya.fecha_emision else '—'}). "
                                     "Un proveedor no repite la serie y el número.")

    emision = data.fecha_emision or hoy()
    if emision > hoy() + timedelta(days=1):
        raise HTTPException(422, "La fecha de emisión no puede ser futura")
    moneda = (data.moneda or cfg.moneda).upper()
    if moneda not in (cfg.moneda, paises.MONEDA_EXTRANJERA):
        raise HTTPException(422, f"Moneda no válida: usa {cfg.moneda} o {paises.MONEDA_EXTRANJERA}")
    tc = Decimal("1")
    if moneda != cfg.moneda:
        if not data.tipo_cambio:
            raise HTTPException(422, f"Indica el tipo de cambio de {moneda} a {cfg.moneda}")
        tc = Decimal(str(data.tipo_cambio))

    # Total y líneas (en la moneda del comprobante)
    suma = sum((d2(Decimal(str(l.cantidad)) * Decimal(str(l.costo_unitario))) if l.subtotal is None
                else d2(l.subtotal)) for l in data.lineas) if data.lineas else Decimal(0)
    total = d2(data.total) if data.total else suma
    if total <= 0:
        raise HTTPException(422, "Indica el total del comprobante o agrega productos")
    if data.lineas and not (_cerca(total, suma) or _cerca(total, d2(suma * Decimal(str(1 + cfg.tasa))))):
        raise HTTPException(422, f"El total ({total}) no coincide con la suma de los productos ({suma}). Revísalo.")
    monto = d2(total * tc)

    con_imp = data.con_impuesto if data.con_impuesto is not None else data.tipo_comprobante in paises.CON_CREDITO_FISCAL
    impuesto = subtotal = None
    if con_imp:
        imp_moneda = d2(data.impuesto) if data.impuesto is not None else d2(total - total / Decimal(str(1 + cfg.tasa)))
        impuesto = d2(imp_moneda * tc)
        subtotal = monto - impuesto

    vence = None
    if data.condicion == "CREDITO":
        # Sin fecha y sin días de crédito del proveedor: deuda sin vencimiento
        vence = data.fecha_vencimiento or (emision + timedelta(days=proveedor.dias_credito)
                                           if proveedor.dias_credito else None)
        if vence and vence < emision:
            raise HTTPException(422, "El vencimiento no puede ser antes de la emisión")

    saldo_ant = d2(proveedor.saldo)
    compra = MovimientoProveedor(
        proveedor_id=proveedor.id, negocio_id=usuario.negocio_id, tipo=COMPRA, usuario_id=usuario.id,
        descripcion=(data.descripcion or None), monto=monto, saldo_anterior=saldo_ant, saldo_resultante=saldo_ant + monto,
        transcripcion_voz=data.transcripcion_voz, tiene_igv=bool(con_imp), subtotal_sin_igv=subtotal, monto_igv=impuesto,
        numero_comprobante=(f"{serie}-{numero}" if serie and numero else numero), tipo_comprobante=data.tipo_comprobante,
        serie=serie, numero=numero, fecha_emision=emision, moneda=moneda,
        tipo_cambio=(tc if moneda != cfg.moneda else None), monto_moneda=total, condicion=data.condicion,
        fecha_vencimiento=vence, monto_pagado=0, origen=data.origen)
    proveedor.saldo = saldo_ant + monto
    db.add(compra)
    await db.flush()

    for l in data.lineas:
        await _agregar_linea(db, usuario, compra, l, tc)
    await db.flush()
    await recalcular_estado_inventario(db, compra)

    if data.condicion == "CONTADO":
        await _crear_pago(db, usuario, proveedor, monto, emision, data.medio_pago or "EFECTIVO",
                          data.numero_operacion, compra.id, f"Pago al contado {texto_comprobante(compra)}",
                          permitir_exceso=False)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Ese comprobante ya está registrado") from None
    await db.refresh(compra)
    return compra


async def _agregar_linea(db, usuario, compra, l: LineaCompra, tc: Decimal) -> DetalleCompra:
    destino = l.destino or ("INVENTARIO" if l.producto_id else "PENDIENTE")
    if destino in ("INVENTARIO", "YA_INGRESADO") and not l.producto_id:
        raise HTTPException(422, f"Elige el producto de \"{l.descripcion}\"")
    p, creado = None, False
    factor = float(l.factor or 1)
    if destino == "NUEVO":
        p, creado = await _producto_nuevo(db, usuario, compra, l, factor)
        if not creado:
            destino = "INVENTARIO"
    elif destino in ("INVENTARIO", "YA_INGRESADO"):
        p = await _producto(db, usuario.negocio_id, l.producto_id)
        factor = float(l.factor or p.factor_conversion or 1)
    costo_compra = Decimal(str(l.costo_unitario)) * tc
    sub = d2((d2(l.subtotal) if l.subtotal is not None else Decimal(str(l.cantidad)) * Decimal(str(l.costo_unitario))) * tc)
    det = DetalleCompra(
        movimiento_id=compra.id, negocio_id=usuario.negocio_id, producto_id=(p.id if p else None),
        codigo_proveedor=(l.codigo_proveedor or "").strip() or None, presentacion=l.presentacion,
        descripcion=l.descripcion.strip()[:300], destino=destino,
        unidad_compra=(p.unidad_compra.value if p and factor != 1 else (p.unidad_venta.value if p else "UND")),
        cantidad_compra=l.cantidad, factor_conversion=factor, cantidad_stock=l.cantidad * factor,
        costo_unitario_compra=costo_compra.quantize(Decimal("0.0001")),
        costo_unitario_stock=(costo_compra / Decimal(str(factor))).quantize(Decimal("0.0001")), subtotal=sub)
    db.add(det)
    await _destino_al_inventario(db, usuario, compra, det, p, l.precio_venta)
    return det


async def _destino_al_inventario(db, usuario, compra, det: DetalleCompra, p: Producto | None, precio) -> None:
    if p is None:
        return
    if det.destino in ("INVENTARIO", "NUEVO"):
        await _entrar_a_stock(db, usuario, compra, det, p)
    elif det.destino == "YA_INGRESADO":
        await _equivalencia(db, usuario, compra, det, p)    # ya estaba en el stock: no se mueve
    if precio:
        await aplicar_precio(db, usuario, p, precio, "COMPRA", compra.id)


async def resolver_linea(db, usuario, compra_id: UUID, linea_id: UUID, destino: str, producto_id: UUID | None,
                         factor: float | None, precio: float | None, nombre: str | None) -> None:
    """Una línea pendiente pasa a su producto, a un producto nuevo, a "ya lo ingresé" o
    a "no es mercadería". Recién ahí mueve el stock."""
    compra = await obtener_compra(db, usuario.negocio_id, compra_id)
    det = (await db.execute(select(DetalleCompra).where(DetalleCompra.id == linea_id,
                                                        DetalleCompra.movimiento_id == compra.id))).scalar_one_or_none()
    if not det:
        raise HTTPException(404, "Línea no encontrada")
    if det.producto_id or det.destino not in (None, "PENDIENTE"):
        raise HTTPException(409, "Esta línea ya está resuelta")
    if destino == "PENDIENTE":
        raise HTTPException(422, "Elige qué hacer con la línea")
    f = float(factor or det.factor_conversion or 1)
    p = None
    if destino == "NUEVO":
        p, creado = await _producto_nuevo(db, usuario, compra, LineaCompra(
            descripcion=det.descripcion, nombre_producto=nombre, presentacion=det.presentacion,
            cantidad=det.cantidad_compra, costo_unitario=float(det.costo_unitario_compra)), f)
        if not creado:
            destino = "INVENTARIO"
    elif destino in ("INVENTARIO", "YA_INGRESADO"):
        if not producto_id:
            raise HTTPException(422, "Elige el producto")
        p = await _producto(db, usuario.negocio_id, producto_id)
    det.destino = destino
    if p:
        det.producto_id, det.factor_conversion, det.cantidad_stock = p.id, f, det.cantidad_compra * f
        det.costo_unitario_stock = (Decimal(str(det.costo_unitario_compra)) / Decimal(str(f))).quantize(Decimal("0.0001"))
    await _destino_al_inventario(db, usuario, compra, det, p, precio)
    await db.flush()
    await recalcular_estado_inventario(db, compra)
    await db.commit()


async def agregar_lineas(db, usuario, compra_id: UUID, lineas: list[LineaCompra]) -> None:
    """Completa una compra registrada solo con el monto (o le suma líneas)."""
    compra = await obtener_compra(db, usuario.negocio_id, compra_id)
    cfg = paises.config(await pais_negocio(db, usuario.negocio_id))
    tc = Decimal(str(compra.tipo_cambio)) if compra.tipo_cambio else Decimal("1")
    total = d2(compra.monto_moneda if compra.monto_moneda is not None else compra.monto)
    previas = sum((d2(Decimal(str(x))) for x in (await db.execute(select(DetalleCompra.subtotal).where(
        DetalleCompra.movimiento_id == compra.id))).scalars().all()), Decimal(0)) / tc
    nuevas = sum((d2(l.subtotal) if l.subtotal is not None else d2(Decimal(str(l.cantidad)) * Decimal(str(l.costo_unitario))))
                 for l in lineas)
    suma = d2(previas + nuevas)
    if not (_cerca(total, suma) or _cerca(total, d2(suma * Decimal(str(1 + cfg.tasa))))):
        raise HTTPException(422, f"Los productos suman {suma} y el comprobante es de {total}. "
                                 "Agrega lo que falta (flete, bolsas… como \"No es mercadería\") o corrige las cantidades.")
    for l in lineas:
        await _agregar_linea(db, usuario, compra, l, tc)
    if compra.inventario_estado == "NO_APLICA":
        compra.inventario_estado = None
    await db.flush()
    await recalcular_estado_inventario(db, compra)
    await db.commit()


async def marcar_estado_inventario(db, usuario, compra_id: UUID, estado: str) -> None:
    compra = await obtener_compra(db, usuario.negocio_id, compra_id)
    if estado == "NO_APLICA":
        pendientes = (await db.execute(select(func.count()).select_from(DetalleCompra).where(
            DetalleCompra.movimiento_id == compra.id, DetalleCompra.destino == "PENDIENTE"))).scalar_one()
        if pendientes:
            raise HTTPException(409, "Esta compra tiene productos por resolver: elige qué hacer con cada uno")
        compra.inventario_estado = "NO_APLICA"
    else:
        compra.inventario_estado = None
        await recalcular_estado_inventario(db, compra)
    await db.commit()


# ── Pagos ────────────────────────────────────────────────────────────────────

async def _compras_pendientes(db, proveedor_id, primero: UUID | None):
    filas = (await db.execute(select(MovimientoProveedor).where(
        MovimientoProveedor.proveedor_id == proveedor_id, MovimientoProveedor.tipo == COMPRA,
        MovimientoProveedor.eliminado == False,  # noqa: E712
        MovimientoProveedor.monto > MovimientoProveedor.monto_pagado).with_for_update()
        .order_by(MovimientoProveedor.fecha_vencimiento.asc().nulls_last(),
                  MovimientoProveedor.fecha_emision.asc().nulls_last(), MovimientoProveedor.created_at))).scalars().all()
    if primero:
        filas = sorted(filas, key=lambda m: m.id != primero)
    return filas


async def _aplicar(db, pago: MovimientoProveedor, monto: Decimal, primero: UUID | None) -> tuple[Decimal, list]:
    resto, aplicadas = monto, []
    for c in await _compras_pendientes(db, pago.proveedor_id, primero):
        if resto <= 0:
            break
        libre = d2(c.monto) - d2(c.monto_pagado)
        aplica = min(libre, resto)
        if aplica <= 0:
            continue
        c.monto_pagado = d2(c.monto_pagado) + aplica
        db.add(AplicacionPago(negocio_id=pago.negocio_id, pago_id=pago.id, compra_id=c.id, monto=aplica))
        aplicadas.append((c, aplica))
        resto -= aplica
    return resto, aplicadas


async def _crear_pago(db, usuario, proveedor: Proveedor, monto: Decimal, fecha: date, medio: str,
                      operacion: str | None, compra_id: UUID | None, descripcion: str | None,
                      permitir_exceso: bool, transcripcion: str | None = None, tipo_comprobante: str | None = None,
                      serie: str | None = None, numero: str | None = None) -> MovimientoProveedor:
    saldo_ant = d2(proveedor.saldo)
    if not permitir_exceso and monto > saldo_ant + CENT:
        raise HTTPException(400, f"El pago ({monto}) supera lo que le debes a {proveedor.nombre} ({saldo_ant})")
    pago = MovimientoProveedor(
        proveedor_id=proveedor.id, negocio_id=usuario.negocio_id, tipo=PAGO, usuario_id=usuario.id,
        descripcion=descripcion, monto=monto, saldo_anterior=saldo_ant, saldo_resultante=saldo_ant - monto,
        transcripcion_voz=transcripcion, fecha_emision=fecha, medio_pago=(medio or "EFECTIVO").upper()[:20],
        numero_operacion=operacion, origen="MANUAL", tipo_comprobante=tipo_comprobante, serie=serie, numero=numero,
        numero_comprobante=(f"{serie}-{numero}" if serie and numero else None))
    proveedor.saldo = saldo_ant - monto
    db.add(pago)
    await db.flush()
    await _aplicar(db, pago, monto, compra_id)
    return pago


async def registrar_pago(db: AsyncSession, usuario, data: PagoCreate, permitir_exceso=False,
                         transcripcion: str | None = None) -> MovimientoProveedor:
    proveedor = (await db.execute(select(Proveedor).where(
        Proveedor.id == data.proveedor_id, Proveedor.negocio_id == usuario.negocio_id).with_for_update())).scalar_one_or_none()
    if not proveedor:
        raise HTTPException(404, "Proveedor no encontrado")
    if d2(proveedor.saldo) <= 0 and not permitir_exceso:
        raise HTTPException(400, "Este proveedor no tiene deuda pendiente — no se puede registrar un pago")
    if data.compra_id:
        c = await obtener_compra(db, usuario.negocio_id, data.compra_id)
        if c.proveedor_id != proveedor.id:
            raise HTTPException(422, "Ese comprobante es de otro proveedor")
    fecha = data.fecha or hoy()
    if fecha > hoy() + timedelta(days=1):
        raise HTTPException(422, "La fecha del pago no puede ser futura")
    medio = (data.medio_pago or "EFECTIVO").upper()
    pago = await _crear_pago(db, usuario, proveedor, d2(data.monto), fecha, medio, data.numero_operacion,
                             data.compra_id, data.descripcion, permitir_exceso, transcripcion,
                             tipo_comprobante=("NOTA_CREDITO" if medio == "NOTA_CREDITO" else None),
                             numero=(data.numero_operacion if medio == "NOTA_CREDITO" else None))
    await db.commit()
    await db.refresh(pago)
    return pago


# ── Eliminar (revertir) ──────────────────────────────────────────────────────

async def eliminar_movimiento(db: AsyncSession, usuario, mov: MovimientoProveedor) -> None:
    """Compra: revierte stock (si no se vendió ya), costo promedio, su pago al contado y la deuda.
    Pago: deshace sus aplicaciones y devuelve la deuda."""
    proveedor = (await db.execute(select(Proveedor).where(Proveedor.id == mov.proveedor_id).with_for_update())).scalar_one()
    if mov.tipo == PAGO:
        for a in (await db.execute(select(AplicacionPago).where(AplicacionPago.pago_id == mov.id))).scalars().all():
            c = (await db.execute(select(MovimientoProveedor).where(MovimientoProveedor.id == a.compra_id))).scalar_one()
            c.monto_pagado = max(d2(c.monto_pagado) - d2(a.monto), Decimal(0))
            await db.delete(a)
        proveedor.saldo = d2(proveedor.saldo) + d2(mov.monto)
        mov.eliminado = True
        return

    await anular_compra(db, usuario, mov, proveedor, "DEVUELTO")


async def _pagos_de_compra(db, compra: MovimientoProveedor) -> list[tuple[AplicacionPago, MovimientoProveedor]]:
    filas = (await db.execute(select(AplicacionPago, MovimientoProveedor)
                              .join(MovimientoProveedor, MovimientoProveedor.id == AplicacionPago.pago_id)
                              .where(AplicacionPago.compra_id == compra.id))).all()
    return [(a, p) for a, p in filas if not p.eliminado]


async def _lineas_que_vuelven(db, usuario, compra) -> list[tuple[DetalleCompra, Producto]]:
    detalles = (await db.execute(select(DetalleCompra).where(DetalleCompra.movimiento_id == compra.id))).scalars().all()
    out = []
    for det in detalles:
        if det.producto_id and det.destino in (None, "INVENTARIO", "NUEVO"):
            p = await _producto(db, usuario.negocio_id, det.producto_id)
            if p.unidad_venta != UnidadMedida.SRV:
                out.append((det, p))
    return out


async def otra_deuda(db, compra: MovimientoProveedor) -> Decimal:
    """Lo que se le debe al proveedor por OTRAS compras (sin contar esta)."""
    pend = await _compras_pendientes(db, compra.proveedor_id, None)
    return sum((d2(c.monto) - d2(c.monto_pagado) for c in pend if c.id != compra.id), Decimal(0))


async def resumen_anulacion(db, usuario, compra: MovimientoProveedor) -> dict:
    """[v2.2] Lo que pasará al anular, para preguntar antes: stock que sale, deuda que se
    cancela y cuánto pagado hay que recuperar (el proveedor lo devuelve o se descuenta)."""
    pagado = sum((d2(a.monto) for a, _ in await _pagos_de_compra(db, compra)), Decimal(0))
    deuda = max(d2(compra.monto) - pagado, Decimal(0))
    otras = await otra_deuda(db, compra)
    productos, bloqueo = [], None
    for det, p in await _lineas_que_vuelven(db, usuario, compra):
        productos.append({"producto_id": str(p.id), "nombre": p.nombre, "cantidad": det.cantidad_stock,
                          "stock_actual": float(p.stock_actual or 0)})
        if not bloqueo and float(p.stock_actual or 0) + 1e-9 < det.cantidad_stock:
            bloqueo = (f"ya vendiste parte de \"{p.nombre}\" de esta compra (quedan {float(p.stock_actual):g} y la "
                       f"compra trajo {det.cantidad_stock:g}). Corrige con un ajuste de inventario.")
    return {"comprobante": texto_comprobante(compra), "total": float(d2(compra.monto)), "pagado": float(pagado),
            "deuda_que_se_anula": float(deuda), "otra_deuda": float(otras),
            "se_puede_descontar": float(min(pagado, otras)), "productos": productos, "bloqueo": bloqueo}


async def anular_compra(db, usuario, mov: MovimientoProveedor, proveedor: Proveedor | None = None,
                        reembolso: str = "DEVUELTO") -> dict:
    """[v2.2] Anula una compra: saca del stock lo que trajo, cancela lo que se debía y, si
    ya se había pagado algo, ese dinero:
    - DEVUELTO: el proveedor lo devuelve (el pago se revierte por ese monto);
    - DESCONTAR: se descuenta de lo que se le debe por otras compras (lo que no alcance
      a descontarse, el proveedor lo devuelve)."""
    if proveedor is None:
        proveedor = (await db.execute(select(Proveedor).where(Proveedor.id == mov.proveedor_id).with_for_update())).scalar_one()
    resumen = await resumen_anulacion(db, usuario, mov)
    if resumen["bloqueo"]:
        raise HTTPException(409, "No se puede anular: " + resumen["bloqueo"])
    comp = texto_comprobante(mov)
    for det, p in await _lineas_que_vuelven(db, usuario, mov):
        stock, costo = float(p.stock_actual), float(p.costo_promedio or 0)
        nuevo = stock - det.cantidad_stock
        if nuevo > 0:
            p.costo_promedio = round(max((stock * costo - det.cantidad_stock * float(det.costo_unitario_stock)) / nuevo, 0), 4)
        p.stock_actual = nuevo
        db.add(MovimientoKardex(
            negocio_id=usuario.negocio_id, producto_id=p.id, usuario_id=usuario.id, tipo=TipoKardex.DEVOLUCION_COMPRA,
            cantidad=det.cantidad_stock, costo_unitario=float(det.costo_unitario_stock), saldo_resultante=nuevo,
            referencia_tipo="COMPRA", referencia_id=mov.id, proveedor_id=mov.proveedor_id, compra_id=mov.id,
            descripcion=f"Anulación compra {comp}"[:500]))
        if det.destino == "NUEVO" and nuevo <= 0 and p.precio_pendiente:
            p.activo = False        # producto creado por esta compra que queda vacío y sin precio

    # La compra sale de la deuda
    aplicados = await _pagos_de_compra(db, mov)
    for a, _ in aplicados:
        await db.delete(a)
    proveedor.saldo = d2(proveedor.saldo) - d2(mov.monto)
    mov.monto_pagado = 0
    mov.eliminado = True
    await db.flush()

    devuelto = descontado = Decimal(0)
    for a, pago in aplicados:
        libre = d2(a.monto)
        if reembolso == "DESCONTAR":
            resto, apl = await _aplicar(db, pago, libre, None)
            descontado += libre - resto
            libre = resto
        if libre > 0:
            # el proveedor devuelve este dinero: el pago se revierte por ese monto
            devuelto += libre
            proveedor.saldo = d2(proveedor.saldo) + libre
            otras = (await db.execute(select(func.count()).select_from(AplicacionPago)
                                      .where(AplicacionPago.pago_id == pago.id))).scalar_one()
            nota = f"Reembolso {libre:.2f} por anulación de {comp}"
            if otras == 0 and libre >= d2(pago.monto) - CENT:
                pago.eliminado = True
            else:
                pago.monto = d2(pago.monto) - libre
            pago.descripcion = (f"{pago.descripcion} · {nota}" if pago.descripcion else nota)[:500]
    return {"comprobante": comp, "total": float(d2(mov.monto)), "deuda_anulada": resumen["deuda_que_se_anula"],
            "reembolso": float(devuelto), "descontado": float(descontado),
            "productos": len(resumen["productos"])}


# ── Consultas ────────────────────────────────────────────────────────────────

async def obtener_compra(db, negocio_id, compra_id) -> MovimientoProveedor:
    c = (await db.execute(select(MovimientoProveedor).where(
        MovimientoProveedor.id == compra_id, MovimientoProveedor.negocio_id == negocio_id,
        MovimientoProveedor.tipo == COMPRA, MovimientoProveedor.eliminado == False))).scalar_one_or_none()  # noqa: E712
    if not c:
        raise HTTPException(404, "Compra no encontrada")
    return c


def estado(c: MovimientoProveedor, ref: date | None = None) -> tuple[str, int | None]:
    ref = ref or hoy()
    saldo = d2(c.monto) - d2(c.monto_pagado)
    dias = (c.fecha_vencimiento - ref).days if c.fecha_vencimiento else None
    if saldo <= 0:
        return "PAGADA", dias
    if dias is not None and dias < 0:
        return "VENCIDA", dias
    return ("PARCIAL" if d2(c.monto_pagado) > 0 else "PENDIENTE"), dias


async def compra_response(db, c: MovimientoProveedor, proveedor: Proveedor | None = None,
                          detalle: bool = True) -> CompraResponse:
    proveedor = proveedor or (await db.execute(select(Proveedor).where(Proveedor.id == c.proveedor_id))).scalar_one()
    est, dias = estado(c)
    lineas, pagos, por_asociar = [], [], 0
    if detalle:
        filas = (await db.execute(select(DetalleCompra, Producto).outerjoin(
            Producto, Producto.id == DetalleCompra.producto_id).where(DetalleCompra.movimiento_id == c.id))).all()
        for d, prod in filas:
            costo_u = float(d.costo_unitario_stock)
            precio = float(prod.precio_venta) if prod else None
            lineas.append(LineaResponse(
                id=d.id, producto_id=d.producto_id, producto_nombre=prod.nombre if prod else None,
                codigo_proveedor=d.codigo_proveedor, descripcion=d.descripcion, presentacion=d.presentacion,
                cantidad=d.cantidad_compra, factor=d.factor_conversion, cantidad_stock=d.cantidad_stock,
                costo_unitario=float(d.costo_unitario_compra), subtotal=float(d.subtotal),
                por_asociar=(d.destino or ("PENDIENTE" if d.producto_id is None else "INVENTARIO")) == "PENDIENTE",
                destino=d.destino or ("PENDIENTE" if d.producto_id is None else "INVENTARIO"),
                costo_por_unidad=costo_u, precio_venta=precio,
                producto_bloqueado=bool(prod and prod.precio_pendiente),
                a_perdida=bool(prod and precio and not prod.precio_pendiente and costo_u >= precio)))
        por_asociar = sum(1 for l in lineas if l.por_asociar)
        for a, p in (await db.execute(select(AplicacionPago, MovimientoProveedor).join(
                MovimientoProveedor, MovimientoProveedor.id == AplicacionPago.pago_id)
                .where(AplicacionPago.compra_id == c.id).order_by(MovimientoProveedor.fecha_emision))).all():
            pagos.append(AplicacionResponse(pago_id=p.id, compra_id=c.id, monto=float(a.monto), fecha=p.fecha_emision,
                                            medio_pago=p.medio_pago, comprobante=texto_comprobante(c)))
    else:
        por_asociar = (await db.execute(select(func.count()).select_from(DetalleCompra).where(
            DetalleCompra.movimiento_id == c.id, DetalleCompra.destino == "PENDIENTE"))).scalar_one()
    return CompraResponse(
        id=c.id, proveedor_id=proveedor.id, proveedor_nombre=proveedor.nombre, proveedor_ruc=proveedor.ruc,
        tipo_comprobante=c.tipo_comprobante, comprobante=texto_comprobante(c), serie=c.serie, numero=c.numero,
        fecha_emision=c.fecha_emision, fecha_vencimiento=c.fecha_vencimiento, condicion=c.condicion, moneda=c.moneda,
        tipo_cambio=float(c.tipo_cambio) if c.tipo_cambio is not None else None,
        monto_moneda=float(c.monto_moneda) if c.monto_moneda is not None else None,
        total=float(c.monto), subtotal=float(c.subtotal_sin_igv) if c.subtotal_sin_igv is not None else None,
        impuesto=float(c.monto_igv) if c.monto_igv is not None else None, pagado=float(c.monto_pagado or 0),
        saldo=float(d2(c.monto) - d2(c.monto_pagado)), estado=est, dias_para_vencer=dias, descripcion=c.descripcion,
        origen=c.origen, lineas_por_asociar=por_asociar, inventario_estado=c.inventario_estado,
        productos_sin_precio=len({l.producto_id for l in lineas if l.producto_bloqueado}),
        lineas=lineas, pagos=pagos, created_at=c.created_at)


async def pago_response(db, pago: MovimientoProveedor) -> PagoResponse:
    apl = []
    for a, c in (await db.execute(select(AplicacionPago, MovimientoProveedor).join(
            MovimientoProveedor, MovimientoProveedor.id == AplicacionPago.compra_id)
            .where(AplicacionPago.pago_id == pago.id)
            .order_by(MovimientoProveedor.fecha_vencimiento.asc().nulls_last(), MovimientoProveedor.fecha_emision))).all():
        apl.append(AplicacionResponse(pago_id=pago.id, compra_id=c.id, monto=float(a.monto), fecha=pago.fecha_emision,
                                      medio_pago=pago.medio_pago, comprobante=texto_comprobante(c)))
    saldo = (await db.execute(select(Proveedor.saldo).where(Proveedor.id == pago.proveedor_id))).scalar_one()
    return PagoResponse(id=pago.id, proveedor_id=pago.proveedor_id, monto=float(pago.monto), fecha=pago.fecha_emision,
                        medio_pago=pago.medio_pago, numero_operacion=pago.numero_operacion,
                        descripcion=pago.descripcion, aplicaciones=apl,
                        sin_aplicar=float(d2(pago.monto) - sum(d2(a.monto) for a in apl)), saldo_proveedor=float(saldo))


async def listar_compras(db, negocio_id, proveedor_id=None, estado_f=None, desde=None, hasta=None,
                         limite=100, inventario: str | None = None) -> list[CompraResponse]:
    q = select(MovimientoProveedor, Proveedor).join(Proveedor, Proveedor.id == MovimientoProveedor.proveedor_id).where(
        MovimientoProveedor.negocio_id == negocio_id, MovimientoProveedor.tipo == COMPRA,
        MovimientoProveedor.eliminado == False)  # noqa: E712
    if proveedor_id:
        q = q.where(MovimientoProveedor.proveedor_id == proveedor_id)
    if inventario:
        q = q.where(MovimientoProveedor.inventario_estado == inventario)
    if desde:
        q = q.where(MovimientoProveedor.fecha_emision >= desde)
    if hasta:
        q = q.where(MovimientoProveedor.fecha_emision <= hasta)
    if estado_f in ("PENDIENTE", "PARCIAL", "VENCIDA", "POR_PAGAR"):
        q = q.where(MovimientoProveedor.monto > MovimientoProveedor.monto_pagado)
    elif estado_f == "PAGADA":
        q = q.where(MovimientoProveedor.monto <= MovimientoProveedor.monto_pagado)
    q = q.order_by(MovimientoProveedor.fecha_emision.desc().nulls_last(), MovimientoProveedor.created_at.desc()).limit(
        min(max(limite, 1), 500))
    out = [await compra_response(db, c, p, detalle=False) for c, p in (await db.execute(q)).all()]
    if estado_f in ("PENDIENTE", "PARCIAL", "VENCIDA"):
        out = [c for c in out if c.estado == estado_f]
    return out


async def cuentas_por_pagar(db, negocio_id) -> CuentasPorPagar:
    cfg = paises.config(await pais_negocio(db, negocio_id))
    filas = (await db.execute(select(MovimientoProveedor, Proveedor).join(
        Proveedor, Proveedor.id == MovimientoProveedor.proveedor_id).where(
        MovimientoProveedor.negocio_id == negocio_id, MovimientoProveedor.tipo == COMPRA,
        MovimientoProveedor.eliminado == False,  # noqa: E712
        MovimientoProveedor.monto > MovimientoProveedor.monto_pagado))).all()
    ref = hoy()
    resumen: dict[UUID, ResumenProveedor] = {}
    alertas = []
    for c, p in filas:
        saldo = float(d2(c.monto) - d2(c.monto_pagado))
        r = resumen.setdefault(p.id, ResumenProveedor(proveedor_id=p.id, nombre=p.nombre, ruc=p.ruc, deuda=0, vencido=0,
                                                      por_vencer_7d=0, comprobantes_pendientes=0,
                                                      proximo_vencimiento=None))
        r.deuda = round(r.deuda + saldo, 2)
        r.comprobantes_pendientes += 1
        if c.fecha_vencimiento:
            dias = (c.fecha_vencimiento - ref).days
            if dias < 0:
                r.vencido = round(r.vencido + saldo, 2)
            elif dias <= 7:
                r.por_vencer_7d = round(r.por_vencer_7d + saldo, 2)
            if dias >= 0 and (r.proximo_vencimiento is None or c.fecha_vencimiento < r.proximo_vencimiento):
                r.proximo_vencimiento = c.fecha_vencimiento
            if dias <= DIAS_ALERTA:
                alertas.append(AlertaPago(compra_id=c.id, proveedor_id=p.id, proveedor_nombre=p.nombre,
                                          comprobante=texto_comprobante(c), saldo=saldo,
                                          fecha_vencimiento=c.fecha_vencimiento, dias=dias,
                                          tipo="VENCIDA" if dias < 0 else "POR_VENCER"))
    # Deuda antigua sin comprobante detallado (saldo del proveedor mayor a sus compras pendientes)
    provs = sorted(resumen.values(), key=lambda r: (-r.vencido, -r.deuda))
    alertas.sort(key=lambda a: a.dias)
    return CuentasPorPagar(moneda=cfg.moneda, simbolo=cfg.simbolo, deuda_total=round(sum(r.deuda for r in provs), 2),
                           vencido_total=round(sum(r.vencido for r in provs), 2),
                           por_vencer_total=round(sum(r.por_vencer_7d for r in provs), 2),
                           proveedores=provs, alertas=alertas)


async def estado_cuenta(db, negocio_id, proveedor_id, desde: date | None, hasta: date | None) -> EstadoCuenta:
    p = (await db.execute(select(Proveedor).where(Proveedor.id == proveedor_id,
                                                  Proveedor.negocio_id == negocio_id))).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Proveedor no encontrado")
    pais = await pais_negocio(db, negocio_id)
    cfg = paises.config(pais)
    movs = (await db.execute(select(MovimientoProveedor).where(
        MovimientoProveedor.proveedor_id == p.id, MovimientoProveedor.eliminado == False)  # noqa: E712
        .order_by(MovimientoProveedor.fecha_emision.asc().nulls_first(), MovimientoProveedor.created_at))).scalars().all()
    saldo = Decimal(0)
    inicial = Decimal(0)
    lista, compras, pagos = [], Decimal(0), Decimal(0)
    for m in movs:
        f = m.fecha_emision or m.created_at.astimezone(TZ).date()
        cargo = d2(m.monto) if m.tipo == COMPRA else Decimal(0)
        abono = d2(m.monto) if m.tipo == PAGO else Decimal(0)
        if desde and f < desde:
            inicial += cargo - abono
            saldo = inicial
            continue
        if hasta and f > hasta:
            continue
        saldo += cargo - abono
        compras += cargo
        pagos += abono
        if m.tipo == COMPRA:
            doc = f"{paises.config(pais).comprobantes.get(m.tipo_comprobante or 'OTRO', 'Compra')} {texto_comprobante(m)}"
            est = estado(m)[0]
        else:
            doc = f"Pago · {(m.medio_pago or 'EFECTIVO').title()}" + (f" · Op. {m.numero_operacion}" if m.numero_operacion else "")
            est = None
        lista.append(MovimientoEstadoCuenta(fecha=f, tipo=m.tipo.value, id=m.id, documento=doc, detalle=m.descripcion,
                                            cargo=float(cargo), abono=float(abono), saldo=float(saldo),
                                            registrado=m.created_at, estado=est))
    return EstadoCuenta(proveedor_id=p.id, proveedor_nombre=p.nombre, proveedor_ruc=p.ruc, etiqueta_id=etiqueta(pais),
                        moneda=cfg.moneda, simbolo=cfg.simbolo, desde=desde, hasta=hasta, saldo_inicial=float(inicial),
                        total_compras=float(compras), total_pagos=float(pagos), saldo_final=float(saldo),
                        movimientos=lista)


# ── Borradores (Excel, voz, XML, foto/PDF) ──────────────────────────────────

async def ultima_compra_producto(db, negocio_id, producto_id, proveedor_id=None) -> dict | None:
    """[v2.2] Lo que se sabe de la última compra de un producto (de este proveedor si la hay;
    si no, de cualquiera): presentación, unidades por presentación, costo, código del proveedor."""
    base = (select(DetalleCompra, MovimientoProveedor.fecha_emision, Proveedor.nombre)
            .join(MovimientoProveedor, MovimientoProveedor.id == DetalleCompra.movimiento_id)
            .join(Proveedor, Proveedor.id == MovimientoProveedor.proveedor_id)
            .where(DetalleCompra.negocio_id == negocio_id, DetalleCompra.producto_id == producto_id,
                   MovimientoProveedor.eliminado == False)  # noqa: E712
            .order_by(MovimientoProveedor.fecha_emision.desc(), MovimientoProveedor.created_at.desc()).limit(1))
    fila = None
    if proveedor_id:
        fila = (await db.execute(base.where(MovimientoProveedor.proveedor_id == proveedor_id))).first()
    mismo_proveedor = fila is not None
    if not fila:
        fila = (await db.execute(base)).first()
    codigo = None
    if proveedor_id:
        codigo = (await db.execute(select(ProductoProveedor.codigo_proveedor).where(
            ProductoProveedor.proveedor_id == proveedor_id, ProductoProveedor.producto_id == producto_id))).scalar_one_or_none()
    if not fila:
        return {"codigo_proveedor": codigo} if codigo else None
    det, fecha, prov_nombre = fila
    return {
        "fecha": fecha.isoformat() if fecha else None, "proveedor": prov_nombre, "mismo_proveedor": mismo_proveedor,
        "presentacion": det.presentacion, "unidad_compra": det.unidad_compra,
        "cantidad": float(det.cantidad_compra or 0), "factor": float(det.factor_conversion or 1),
        "costo_presentacion": float(det.costo_unitario_compra or 0), "costo_unidad": float(det.costo_unitario_stock or 0),
        # el código de OTRO proveedor no sirve para este
        "codigo_proveedor": codigo or (det.codigo_proveedor if mismo_proveedor or not proveedor_id else None),
        "descripcion": det.descripcion,
    }


async def completar_borrador(db, usuario, b: BorradorCompra) -> BorradorCompra:
    """Reconoce el proveedor y los productos y avisa si el comprobante ya existe."""
    pais = await pais_negocio(db, usuario.negocio_id)
    cfg = paises.config(pais)
    if b.tipo_comprobante not in cfg.comprobantes:
        b.avisos.append(f"Tipo de comprobante \"{b.tipo_comprobante}\" no existe en {paises._ID[cfg.codigo].nombre}: se usó Otro")
        b.tipo_comprobante = "OTRO"
    prov = None
    if b.proveedor_id:
        prov = (await db.execute(select(Proveedor).where(Proveedor.id == b.proveedor_id,
                                                         Proveedor.negocio_id == usuario.negocio_id))).scalar_one_or_none()
    elif b.proveedor:
        ruc = b.proveedor.ruc
        if ruc:
            try:
                b.proveedor.ruc = validar_id_fiscal(ruc, pais)[0]
            except ValueError as e:
                b.avisos.append(f"{etiqueta(pais)} del proveedor: {e}")
        prov = await buscar_proveedor(db, usuario.negocio_id, pais, b.proveedor.ruc, b.proveedor.nombre)
    if prov:
        b.proveedor_id, b.proveedor_encontrado = prov.id, True
        b.proveedor = b.proveedor or None
        if b.condicion == "CREDITO" and not b.fecha_vencimiento and b.fecha_emision and prov.dias_credito:
            b.fecha_vencimiento = b.fecha_emision + timedelta(days=prov.dias_credito)
    elif b.proveedor:
        b.avisos.append(f"Proveedor nuevo: se creará \"{b.proveedor.nombre}\" al guardar")
    b.serie, b.numero = normalizar_serie_numero(b.serie, b.numero)
    if prov and b.numero:
        ya = await comprobante_existente(db, prov.id, b.serie, b.numero)
        b.ya_registrada_id = ya.id if ya else None
        if ya:
            b.avisos.append(f"El comprobante {texto_comprobante(ya)} ya está registrado")
    productos = (await db.execute(select(Producto).where(Producto.negocio_id == usuario.negocio_id,
                                                         Producto.activo == True))).scalars().all()  # noqa: E712
    por_id = {p.id: p for p in productos}
    cfg = await config_compras(db, usuario.negocio_id)
    nuevos = pendientes = perdida = 0
    catalogo_voz = None
    for l in b.lineas:
        if l.producto_id and l.producto_id not in por_id:
            l.producto_id = None
        if not l.producto_id and l.destino not in ("NO_INVENTARIO", "NUEVO"):
            l.producto_id = await sugerir_producto(db, usuario.negocio_id, b.proveedor_id, l.codigo_proveedor,
                                                   l.descripcion, productos)
            if not l.producto_id and b.origen == "VOZ":
                # [v2.2] el mismo emparejamiento de la voz de ventas (apodos, presentaciones 1 kg / 5 kg)
                from app.services.voz_ventas import catalogo as _catalogo, emparejar as _emparejar
                if catalogo_voz is None:
                    catalogo_voz = await _catalogo(db, usuario.negocio_id)
                prod_voz, puntaje, _ = _emparejar(l.descripcion, catalogo_voz)
                if prod_voz and puntaje >= 60:
                    l.producto_id = prod_voz.id
        p = por_id.get(l.producto_id) if l.producto_id else None
        if p and b.origen == "VOZ" and (l.factor is None or not l.costo_unitario or not l.codigo_proveedor):
            # [v2.2] lo que no se dictó se toma de la última compra de ese producto
            ultima = await ultima_compra_producto(db, usuario.negocio_id, p.id, b.proveedor_id)
            if l.factor is None:
                l.factor = (ultima or {}).get("factor") or float(p.factor_conversion or 1)
            if not l.presentacion and ultima and ultima.get("presentacion"):
                l.presentacion = ultima["presentacion"]
            if not l.codigo_proveedor and ultima and ultima.get("codigo_proveedor"):
                l.codigo_proveedor = ultima["codigo_proveedor"]
            if not l.costo_unitario and ultima and ultima.get("costo_presentacion"):
                l.costo_unitario = round(ultima["costo_presentacion"], 4)
                b.avisos.append(f"{p.nombre}: no se dijo el precio; se usó el de la última compra "
                                f"({ultima['costo_presentacion']:.2f}). Revísalo.")
        if l.factor is None and b.origen == "VOZ":
            l.factor = 1
        if not l.costo_unitario and b.origen == "VOZ":
            b.avisos.append(f"Falta el precio de «{l.descripcion}»: escríbelo antes de guardar.")
        if p:
            l.destino = l.destino if l.destino in ("INVENTARIO", "YA_INGRESADO") else "INVENTARIO"
            l.producto_nombre, l.unidad_venta = p.nombre, p.unidad_venta.value
            l.precio_venta_actual, l.costo_actual = float(p.precio_venta), float(p.costo_promedio or 0)
            factor = float(l.factor or p.factor_conversion or 1)
            if cfg.alerta_perdida and not p.precio_pendiente and float(p.precio_venta) > 0 \
                    and (l.costo_unitario * float(b.tipo_cambio or 1)) / factor >= float(p.precio_venta):
                perdida += 1
        elif l.destino not in ("NO_INVENTARIO", "NUEVO"):
            # sin nombre legible ("-") no se puede crear: queda para decidir
            l.destino = "NUEVO" if cfg.productos_nuevos == "BLOQUEADOS" and len(_norm(l.descripcion)) > 2 else "PENDIENTE"
        nuevos += l.destino == "NUEVO"
        pendientes += l.destino == "PENDIENTE"
    if nuevos:
        b.avisos.append(f"{nuevos} producto(s) nuevo(s): se crearán en tu inventario bloqueados para la venta "
                        "hasta que les pongas precio")
    if pendientes:
        b.avisos.append(f"{pendientes} producto(s) sin decidir: elige qué hacer con cada uno o se guardarán sin mover el stock")
    if perdida:
        b.avisos.append(f"{perdida} producto(s) ahora cuestan igual o más que tu precio de venta: revisa el precio")
    return b


# ── [v2.2] Pendientes y precios ──────────────────────────────────────────────

async def pendientes(db, negocio_id) -> Pendientes:
    sin_prod = (await db.execute(select(func.count()).select_from(MovimientoProveedor).where(
        MovimientoProveedor.negocio_id == negocio_id, MovimientoProveedor.tipo == COMPRA,
        MovimientoProveedor.eliminado == False,  # noqa: E712
        MovimientoProveedor.inventario_estado == "PENDIENTE"))).scalar_one()
    precios = await productos_por_precio(db, negocio_id)
    cxp = await cuentas_por_pagar(db, negocio_id)
    return Pendientes(compras_sin_productos=sin_prod,
                      productos_sin_precio=sum(1 for p in precios if p.motivo == "BLOQUEADO"),
                      productos_por_revisar=sum(1 for p in precios if p.motivo != "BLOQUEADO"),
                      pagos_vencidos=sum(1 for a in cxp.alertas if a.tipo == "VENCIDA"),
                      pagos_por_vencer=sum(1 for a in cxp.alertas if a.tipo == "POR_VENCER"))


async def productos_por_precio(db, negocio_id):
    """BLOQUEADO: creado desde una compra sin precio (no se vende). SIN_PRECIO: producto
    antiguo con precio 0 (se vende, solo se marca). PERDIDA: el costo ya alcanzó al precio."""
    from app.schemas.inventario import ProductoPrecio
    cfg = await config_compras(db, negocio_id)
    filtro = [Producto.precio_pendiente == True, Producto.precio_venta <= 0]  # noqa: E712
    if cfg.alerta_perdida:
        filtro.append(Producto.costo_promedio >= Producto.precio_venta)
    filas = (await db.execute(select(Producto, Proveedor.nombre).outerjoin(
        Proveedor, Proveedor.id == Producto.proveedor_id).where(
        Producto.negocio_id == negocio_id, Producto.activo == True,  # noqa: E712
        Producto.unidad_venta != UnidadMedida.SRV, func.coalesce(Producto.costo_promedio, 0) >= 0,
        or_(*filtro)).order_by(Producto.precio_pendiente.desc(), Producto.nombre))).all()
    out = []
    for p, prov in filas:
        precio, costo = float(p.precio_venta or 0), float(p.costo_promedio or 0)
        if p.precio_pendiente:
            motivo = "BLOQUEADO"
        elif precio <= 0:
            motivo = "SIN_PRECIO"
        elif costo > 0 and costo >= precio:
            motivo = "PERDIDA"
        else:
            continue
        out.append(ProductoPrecio(producto_id=p.id, nombre=p.nombre, unidad_venta=p.unidad_venta.value,
                                  stock_actual=float(p.stock_actual or 0), costo_por_unidad=round(costo, 4),
                                  precio_venta=precio, ultimo_proveedor=prov, motivo=motivo))
    return out


async def guardar_precios(db, usuario, items, origen: str):
    from app.schemas.inventario import ResultadoPrecios
    ids = [i.producto_id for i in items]
    prods = {p.id: p for p in (await db.execute(select(Producto).where(
        Producto.negocio_id == usuario.negocio_id, Producto.id.in_(ids)).with_for_update())).scalars().all()}
    res = ResultadoPrecios(actualizados=0, desbloqueados=0)
    for i in items:
        p = prods.get(i.producto_id)
        if not p:
            res.errores.append(f"Producto {i.producto_id} no encontrado")
            continue
        estaba = p.precio_pendiente
        if await aplicar_precio(db, usuario, p, i.precio_venta, origen):
            res.actualizados += 1
            res.desbloqueados += bool(estaba)
        if p.costo_promedio and float(p.costo_promedio) >= float(p.precio_venta):
            res.a_perdida.append(p.nombre)
    await db.commit()
    return res
