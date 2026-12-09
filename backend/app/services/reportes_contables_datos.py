"""
[v2.1] Reportes contables — CÁLCULO de datos (sin formato).

Cinco reportes mensuales pensados para el contador, que CUADRAN entre sí:

  1. Estado de resultados   ventas (contado + crédito) − costo de ventas
  2. Registro de ventas     cada operación con base imponible, IGV y total
  3. Cuentas por cobrar     antigüedad de los fiados al cierre del mes
  4. Inventario valorizado  inicial + compras − costo de ventas ± ajustes = final
  5. Registro de compras    compras a proveedores con IGV (crédito fiscal)

[APRENDE] Criterios que garantizan el cuadre:
  • Mes calendario en hora de Perú (UTC−5, sin horario de verano): una venta
    de las 21:00 del 30/11 es de noviembre, no de diciembre.
  • El COSTO DE VENTAS sale del KARDEX (salidas por venta − devoluciones),
    igual que el inventario: así el reporte 1 y el 4 dan la misma cifra.
  • El inventario de cualquier fecha se reconstruye desde el valor actual
    (stock × costo promedio) restando lo que pasó en el kardex después de esa
    fecha. Inicial y final salen de la misma fórmula, por eso la conciliación
    del reporte 4 cierra exacto.
  • Un fiado registrado directo en la ficha del cliente (sin pasar por Ventas)
    es una venta al crédito: cuenta en ventas y en cuentas por cobrar.
  • Las ventas anuladas no suman, pero se listan en cero en el registro para
    no romper la correlación de números.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cliente import Cliente, MovimientoCliente, TipoMovimiento
from app.models.inventario import AfectacionIGV, Categoria, MovimientoKardex, Producto, TipoKardex
from app.models.negocio import Negocio
from app.models.proveedor import MovimientoProveedor, Proveedor, TipoMovimientoProveedor
from app.models.venta import DetalleVenta, EstadoVenta, MetodoPago, TipoPago, Venta

LIMA = timezone(timedelta(hours=-5))  # Perú no usa horario de verano
TASA_IGV = 0.18
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
MESES_ABREV = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
REGIMENES = {"NRUS": "Nuevo RUS", "RER": "Régimen Especial", "MYPE": "Régimen MYPE Tributario",
             "GENERAL": "Régimen General"}

MEDIO_CORTO = {"EFECTIVO": "Efectivo", "YAPE": "Yape", "PLIN": "Plin", "IZIPAY": "Tarjeta"}

# Signo de cada tipo de kardex sobre las existencias (+ entra, − sale).
SIGNO_KARDEX = {
    TipoKardex.ENTRADA_COMPRA: 1, TipoKardex.AJUSTE_POSITIVO: 1, TipoKardex.DEVOLUCION_VENTA: 1,
    TipoKardex.SALIDA_VENTA: -1, TipoKardex.AJUSTE_NEGATIVO: -1, TipoKardex.DEVOLUCION_COMPRA: -1,
}


def r2(x) -> float:
    return round(float(x or 0) + 0.0, 2)


# ── Período ─────────────────────────────────────────────────────────────────

class Periodo:
    """Mes calendario [desde, hasta) en hora de Lima. Si es el mes en curso,
    el corte es AHORA (el reporte dice "al <hoy>")."""

    def __init__(self, anio: int, mes: int, ahora: datetime | None = None):
        if not (1 <= mes <= 12) or not (2000 <= anio <= 2100):
            raise ValueError("Mes o año inválido")
        self.anio, self.mes = anio, mes
        self.desde = datetime(anio, mes, 1, tzinfo=LIMA)
        sig = datetime(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1, tzinfo=LIMA)
        ahora = ahora or datetime.now(LIMA)
        if self.desde > ahora:
            raise ValueError("Ese mes todavía no empieza")
        self.en_curso = sig > ahora
        self.hasta = min(sig, ahora)
        self.fin_mes = (sig - timedelta(days=1)).date()
        self.corte = self.hasta.astimezone(LIMA).date() if self.en_curso else self.fin_mes

    @property
    def nombre(self) -> str:
        return f"{MESES[self.mes - 1]} {self.anio}"

    @property
    def rango_texto(self) -> str:
        return f"{self.desde.strftime('%d/%m/%Y')} al {self.corte.strftime('%d/%m/%Y')}"

    def anterior(self, n: int = 1) -> "Periodo":
        a, m = self.anio, self.mes - n
        while m < 1:
            m += 12
            a -= 1
        return Periodo(a, m)


# ── Cabecera ────────────────────────────────────────────────────────────────

def _etiqueta_id(pais):
    from app.services.identidad_fiscal import etiqueta
    return etiqueta(pais)


async def cabecera(negocio_id: UUID, db: AsyncSession) -> dict:
    n = (await db.execute(select(Negocio).where(Negocio.id == negocio_id))).scalar_one()
    regimen = (n.regimen_tributario or "").upper() or None
    return {
        "nombre": n.nombre,
        "ruc": n.ruc or None,
        "etiqueta_id": _etiqueta_id(getattr(n, "pais", None)),  # [v2.1] RUC / RUT / NIT
        "direccion": n.direccion or None,
        "regimen": regimen,
        "regimen_texto": REGIMENES.get(regimen, "No indicado"),
        # NRUS no cobra ni declara IGV: el registro de ventas no lo desagrega.
        "desagrega_igv": regimen != "NRUS",
        "emitido": datetime.now(LIMA).strftime("%d/%m/%Y %H:%M"),
    }


# ── Piezas compartidas ──────────────────────────────────────────────────────

def _fiado_directo():
    """FIADO que NO viene de una venta al crédito (esas ya están en Venta.total)."""
    return ~select(Venta.id).where(Venta.movimiento_fiado_id == MovimientoCliente.id).exists()


async def _ventas_mes(neg: UUID, p: Periodo, db: AsyncSession) -> dict:
    rango = (Venta.negocio_id == neg, Venta.created_at >= p.desde, Venta.created_at < p.hasta)
    filas = (await db.execute(
        select(Venta.estado, func.count(), func.sum(Venta.total)).where(*rango).group_by(Venta.estado)
    )).all()
    contado = credito = anul_monto = 0.0
    anul_n = validas = 0
    for estado, n, total in filas:
        if estado == EstadoVenta.ANULADA:
            anul_n += n
            anul_monto += float(total or 0)
        else:
            validas += n
    # [v2.2] Contado y crédito por las partes reales del pago (pago dividido / fiado parcial)
    from app.models.venta import PagoVenta
    por_medio: dict[str, float] = {}
    for metodo, monto in (await db.execute(
            select(PagoVenta.metodo, func.sum(PagoVenta.monto)).join(Venta, Venta.id == PagoVenta.venta_id)
            .where(*rango, Venta.estado == EstadoVenta.ACTIVA).group_by(PagoVenta.metodo))).all():
        monto = float(monto or 0)
        if metodo == "FIADO":
            credito += monto
        else:
            contado += monto
            por_medio[metodo] = por_medio.get(metodo, 0.0) + monto
    fd_n, fd_monto = (await db.execute(
        select(func.count(), func.sum(MovimientoCliente.monto)).where(
            MovimientoCliente.negocio_id == neg, MovimientoCliente.tipo == TipoMovimiento.FIADO,
            MovimientoCliente.eliminado == False,  # noqa: E712
            MovimientoCliente.created_at >= p.desde, MovimientoCliente.created_at < p.hasta,
            _fiado_directo())
    )).one()
    fd_monto = float(fd_monto or 0)
    return {"contado": r2(contado), "credito": r2(credito + fd_monto), "credito_ventas": r2(credito),
            "fiados_directos": r2(fd_monto), "fiados_directos_n": fd_n or 0,
            "total": r2(contado + credito + fd_monto), "operaciones": validas + (fd_n or 0),
            "anuladas_n": anul_n, "anuladas_monto": r2(anul_monto),
            "por_medio": {k: r2(v) for k, v in por_medio.items()}}


async def _kardex_por_tipo(neg: UUID, d1: datetime | None, d2: datetime | None, db: AsyncSession) -> dict:
    """Valor (cantidad × costo) del kardex por tipo en [d1, d2). None = sin límite."""
    q = select(MovimientoKardex.tipo, func.sum(MovimientoKardex.cantidad * MovimientoKardex.costo_unitario)) \
        .where(MovimientoKardex.negocio_id == neg)
    if d1 is not None:
        q = q.where(MovimientoKardex.created_at >= d1)
    if d2 is not None:
        q = q.where(MovimientoKardex.created_at < d2)
    filas = (await db.execute(q.group_by(MovimientoKardex.tipo))).all()
    return {t: float(v or 0) for t, v in filas}


def _costo_ventas(k: dict) -> float:
    return k.get(TipoKardex.SALIDA_VENTA, 0.0) - k.get(TipoKardex.DEVOLUCION_VENTA, 0.0)


async def _cobranzas(neg: UUID, p: Periodo, db: AsyncSession) -> float:
    v = (await db.execute(select(func.sum(MovimientoCliente.monto)).where(
        MovimientoCliente.negocio_id == neg, MovimientoCliente.tipo == TipoMovimiento.PAGO,
        MovimientoCliente.eliminado == False,  # noqa: E712
        MovimientoCliente.created_at >= p.desde, MovimientoCliente.created_at < p.hasta))).scalar()
    return r2(v)


async def _saldo_cxc(neg: UUID, hasta: datetime, db: AsyncSession) -> float:
    fiado = func.sum(func.coalesce(MovimientoCliente.monto, 0)).filter(MovimientoCliente.tipo == TipoMovimiento.FIADO)
    pago = func.sum(func.coalesce(MovimientoCliente.monto, 0)).filter(MovimientoCliente.tipo == TipoMovimiento.PAGO)
    f, pg = (await db.execute(select(fiado, pago).where(
        MovimientoCliente.negocio_id == neg, MovimientoCliente.eliminado == False,  # noqa: E712
        MovimientoCliente.created_at < hasta))).one()
    return r2(float(f or 0) - float(pg or 0))


# ── 1. Estado de resultados ─────────────────────────────────────────────────

async def estado_resultados(neg: UUID, p: Periodo, db: AsyncSession) -> dict:
    ant = p.anterior()

    async def bloque(per: Periodo) -> dict:
        v = await _ventas_mes(neg, per, db)
        costo = r2(_costo_ventas(await _kardex_por_tipo(neg, per.desde, per.hasta, db)))
        util = r2(v["total"] - costo)
        return {**v, "costo": costo, "utilidad": util,
                "margen": round(util / v["total"] * 100, 1) if v["total"] else None}

    actual, previo = await bloque(p), await bloque(ant)
    tendencia = []
    for i in range(5, -1, -1):
        per = p.anterior(i) if i else p
        b = actual if i == 0 else (previo if i == 1 else await bloque(per))
        tendencia.append({"mes": f"{MESES_ABREV[per.mes - 1]} {per.anio}", "ventas": b["total"],
                          "utilidad": b["utilidad"], "margen": b["margen"]})
    return {"actual": actual, "anterior": previo,
            "etiqueta_actual": f"{MESES_ABREV[p.mes - 1]} {p.anio}",
            "etiqueta_anterior": f"{MESES_ABREV[ant.mes - 1]} {ant.anio}",
            "cobranzas": await _cobranzas(neg, p, db),
            "saldo_cxc": await _saldo_cxc(neg, p.hasta, db),
            "tendencia": tendencia}


# ── 2. Registro de ventas ───────────────────────────────────────────────────

async def registro_ventas(neg: UUID, p: Periodo, db: AsyncSession, desagrega_igv: bool) -> dict:
    ventas = (await db.execute(
        select(Venta, Cliente.nombre).outerjoin(Cliente, Cliente.id == Venta.cliente_id)
        .where(Venta.negocio_id == neg, Venta.created_at >= p.desde, Venta.created_at < p.hasta)
        .order_by(Venta.created_at, Venta.codigo)
    )).all()
    # Importe gravado por venta (líneas de productos GRAVADOS o sin producto).
    # COALESCE: SUM(...) FILTER da NULL (no 0) cuando todas las líneas son
    # exoneradas/inafectas; sin esto se tomaba como "todo gravado".
    gravado = func.coalesce(func.sum(DetalleVenta.subtotal).filter(
        (Producto.id.is_(None)) | (Producto.afectacion_igv == AfectacionIGV.GRAVADO)), 0)
    grav_por_venta = dict((await db.execute(
        select(DetalleVenta.venta_id, gravado)
        .outerjoin(Producto, Producto.id == DetalleVenta.producto_id)
        .where(DetalleVenta.negocio_id == neg,
               DetalleVenta.venta_id.in_(select(Venta.id).where(
                   Venta.negocio_id == neg, Venta.created_at >= p.desde, Venta.created_at < p.hasta)))
        .group_by(DetalleVenta.venta_id))).all())

    def partir(total: float, igv_registrado: float, gravado_v: float | None) -> tuple[float, float]:
        """(base, igv) de una operación. Precios con IGV incluido salvo que la
        venta tenga el IGV registrado aparte."""
        if not desagrega_igv:
            return r2(total), 0.0
        if igv_registrado > 0:
            return r2(total - igv_registrado), r2(igv_registrado)
        g = total if gravado_v is None else min(float(gravado_v or 0), total)
        igv = r2(g - g / (1 + TASA_IGV))
        return r2(total - igv), igv

    # [v2.2] Medio(s) reales de cada venta: "Efectivo + Yape", "Efectivo + Fiado"…
    from app.models.venta import PagoVenta
    medios: dict = {}
    for vid, metodo in (await db.execute(select(PagoVenta.venta_id, PagoVenta.metodo).where(
            PagoVenta.venta_id.in_([v.id for v, _ in ventas])).order_by(PagoVenta.created_at))).all():
        medios.setdefault(vid, []).append(metodo)

    filas = []
    for v, cliente in ventas:
        anulada = v.estado == EstadoVenta.ANULADA
        total = 0.0 if anulada else float(v.total)
        base, igv = (0.0, 0.0) if anulada else partir(total, float(v.igv or 0), grav_por_venta.get(v.id))
        nombres = [("Fiado" if m == "FIADO" else MEDIO_CORTO.get(m, m.title())) for m in medios.get(v.id, [])]
        medio = "—" if v.tipo_pago == TipoPago.CREDITO else (" + ".join(dict.fromkeys(nombres)) if nombres else MEDIO_CORTO.get(
            v.metodo_pago.value if v.metodo_pago else "EFECTIVO", "Efectivo"))
        filas.append({"fecha": v.created_at.astimezone(LIMA), "numero": v.codigo,
                      "cliente": cliente or "Público general",
                      "condicion": "Anulada" if anulada else ("Crédito" if v.tipo_pago == TipoPago.CREDITO else "Contado"),
                      "medio": medio, "base": base, "igv": igv, "total": r2(total), "anulada": anulada})
    directos = (await db.execute(
        select(MovimientoCliente, Cliente.nombre).join(Cliente, Cliente.id == MovimientoCliente.cliente_id)
        .where(MovimientoCliente.negocio_id == neg, MovimientoCliente.tipo == TipoMovimiento.FIADO,
               MovimientoCliente.eliminado == False,  # noqa: E712
               MovimientoCliente.created_at >= p.desde, MovimientoCliente.created_at < p.hasta, _fiado_directo())
    )).all()
    for m, cliente in directos:
        total = float(m.monto)
        base, igv = partir(total, 0.0, None)
        filas.append({"fecha": m.created_at.astimezone(LIMA), "numero": "Fiado directo", "cliente": cliente,
                      "condicion": "Crédito", "medio": "—", "base": base, "igv": igv, "total": r2(total),
                      "anulada": False})
    filas.sort(key=lambda f: f["fecha"])
    validas = [f for f in filas if not f["anulada"]]
    resumen = await _ventas_mes(neg, p, db)
    return {"filas": filas,
            "base": r2(sum(f["base"] for f in validas)), "igv": r2(sum(f["igv"] for f in validas)),
            "total": r2(sum(f["total"] for f in validas)), "validas": len(validas),
            "anuladas_n": resumen["anuladas_n"], "anuladas_monto": resumen["anuladas_monto"],
            "contado": resumen["contado"], "credito": resumen["credito"]}


# ── 3. Cuentas por cobrar (antigüedad de saldos) ────────────────────────────

TRAMOS = ("0-30", "31-60", "61-90", "+90")


def _tramo(dias: int) -> str:
    return "0-30" if dias <= 30 else "31-60" if dias <= 60 else "61-90" if dias <= 90 else "+90"


async def cuentas_por_cobrar(neg: UUID, p: Periodo, db: AsyncSession) -> dict:
    """Antigüedad al corte: los pagos se aplican primero a los fiados más antiguos (FIFO)."""
    movs = (await db.execute(
        select(MovimientoCliente.cliente_id, MovimientoCliente.tipo, MovimientoCliente.monto,
               MovimientoCliente.created_at)
        .where(MovimientoCliente.negocio_id == neg, MovimientoCliente.eliminado == False,  # noqa: E712
               MovimientoCliente.created_at < p.hasta)
        .order_by(MovimientoCliente.created_at)
    )).all()
    nombres = dict((await db.execute(select(Cliente.id, Cliente.nombre).where(Cliente.negocio_id == neg))).all())
    por_cliente: dict[UUID, dict] = {}
    for cid, tipo, monto, cuando in movs:
        c = por_cliente.setdefault(cid, {"fiados": [], "pagado": 0.0, "ultimo_pago": None})
        if tipo == TipoMovimiento.FIADO:
            c["fiados"].append([cuando.astimezone(LIMA).date(), float(monto)])
        else:
            c["pagado"] += float(monto)
            c["ultimo_pago"] = cuando.astimezone(LIMA).date()
    clientes, totales, a_favor = [], {t: 0.0 for t in TRAMOS}, 0.0
    for cid, c in por_cliente.items():
        pend = c["pagado"]
        tramos = {t: 0.0 for t in TRAMOS}
        for fila in c["fiados"]:                       # FIFO: el pago cancela lo más antiguo
            aplicado = min(pend, fila[1])
            pend -= aplicado
            resto = fila[1] - aplicado
            if resto > 0.005:
                tramos[_tramo((p.corte - fila[0]).days)] += resto
        saldo = sum(tramos.values())
        if pend > 0.005:
            a_favor += pend                            # pagó de más: saldo a favor del cliente
        if saldo <= 0.005:
            continue
        clientes.append({"cliente": nombres.get(cid, "Cliente eliminado"),
                         "ultimo_pago": c["ultimo_pago"], **{t: r2(v) for t, v in tramos.items()},
                         "saldo": r2(saldo)})
        for t in TRAMOS:
            totales[t] += tramos[t]
    clientes.sort(key=lambda x: -x["saldo"])
    total = r2(sum(totales.values()))
    inicial = await _saldo_cxc(neg, p.desde, db)
    v = await _ventas_mes(neg, p, db)
    return {"clientes": clientes, "tramos": {t: r2(v) for t, v in totales.items()},
            "porcentajes": {t: (round(totales[t] / total * 100, 1) if total else 0.0) for t in TRAMOS},
            "total": total, "deudores": len(clientes), "saldo_a_favor": r2(a_favor),
            "movimiento": {"inicial": inicial, "fiados": v["credito"], "cobranzas": await _cobranzas(neg, p, db),
                           "final": await _saldo_cxc(neg, p.hasta, db)},
            "vencidos_90_n": sum(1 for c in clientes if c["+90"] > 0)}


# ── 4. Inventario valorizado ────────────────────────────────────────────────

async def inventario_valorizado(neg: UUID, p: Periodo, db: AsyncSession) -> dict:
    productos = (await db.execute(
        select(Producto, Categoria.nombre).outerjoin(Categoria, Categoria.id == Producto.categoria_id)
        .where(Producto.negocio_id == neg))).all()

    async def posterior(desde: datetime) -> dict[UUID, tuple[float, float]]:
        """(cantidad neta, valor neto) del kardex de cada producto desde `desde` hasta hoy."""
        filas = (await db.execute(
            select(MovimientoKardex.producto_id, MovimientoKardex.tipo, func.sum(MovimientoKardex.cantidad),
                   func.sum(MovimientoKardex.cantidad * MovimientoKardex.costo_unitario))
            .where(MovimientoKardex.negocio_id == neg, MovimientoKardex.created_at >= desde)
            .group_by(MovimientoKardex.producto_id, MovimientoKardex.tipo))).all()
        acc: dict[UUID, list[float]] = {}
        for pid, tipo, cant, val in filas:
            s = SIGNO_KARDEX.get(tipo, 0)
            a = acc.setdefault(pid, [0.0, 0.0])
            a[0] += s * float(cant or 0)
            a[1] += s * float(val or 0)
        return {k: (v[0], v[1]) for k, v in acc.items()}

    post_fin = await posterior(p.hasta)
    post_ini = await posterior(p.desde)
    detalle, por_cat = [], {}
    valor_final = valor_inicial = 0.0
    for prod, cat in productos:
        valor_hoy = float(prod.stock_actual or 0) * float(prod.costo_promedio or 0)
        q_fin = float(prod.stock_actual or 0) - post_fin.get(prod.id, (0, 0))[0]
        v_fin = valor_hoy - post_fin.get(prod.id, (0, 0))[1]
        valor_inicial += valor_hoy - post_ini.get(prod.id, (0, 0))[1]
        valor_final += v_fin
        if abs(q_fin) < 1e-9 and abs(v_fin) < 0.005:
            continue
        cat = cat or "Sin categoría"
        c = por_cat.setdefault(cat, {"categoria": cat, "items": 0, "valor": 0.0})
        c["items"] += 1
        c["valor"] += v_fin
        detalle.append({"codigo": prod.codigo or "—", "producto": prod.nombre, "unidad": prod.unidad_venta.value,
                        "stock": q_fin, "costo": (v_fin / q_fin) if q_fin else 0.0, "valor": r2(v_fin),
                        "bajo_minimo": prod.activo and float(prod.stock_actual or 0) <= float(prod.stock_minimo or 0)
                        and float(prod.stock_minimo or 0) > 0})
    detalle.sort(key=lambda d: -d["valor"])
    k = await _kardex_por_tipo(neg, p.desde, p.hasta, db)
    compras = k.get(TipoKardex.ENTRADA_COMPRA, 0.0) - k.get(TipoKardex.DEVOLUCION_COMPRA, 0.0)
    ajustes = k.get(TipoKardex.AJUSTE_POSITIVO, 0.0) - k.get(TipoKardex.AJUSTE_NEGATIVO, 0.0)
    costo = _costo_ventas(k)
    # Sin movimiento en 60 días antes del corte, con existencias.
    con_mov = set((await db.execute(select(func.distinct(MovimientoKardex.producto_id)).where(
        MovimientoKardex.negocio_id == neg,
        MovimientoKardex.created_at >= p.hasta - timedelta(days=60),
        MovimientoKardex.created_at < p.hasta))).scalars().all())
    quietos = [prod for prod, _ in productos if prod.id not in con_mov and float(prod.stock_actual or 0) > 0]
    total_cat = sum(c["valor"] for c in por_cat.values()) or 1.0
    categorias = sorted(({**c, "valor": r2(c["valor"]), "pct": round(c["valor"] / total_cat * 100, 1)}
                         for c in por_cat.values()), key=lambda c: -c["valor"])
    return {"detalle": detalle, "categorias": categorias, "items": len(detalle),
            "conciliacion": {"inicial": r2(valor_inicial), "compras": r2(compras), "costo_ventas": r2(costo),
                             "ajustes": r2(ajustes), "final": r2(valor_final)},
            "bajo_minimo": sum(1 for d in detalle if d["bajo_minimo"]),
            "sin_movimiento_n": len(quietos),
            "sin_movimiento_valor": r2(sum(float(q.stock_actual) * float(q.costo_promedio or 0) for q in quietos))}


# ── 5. Registro de compras ──────────────────────────────────────────────────

_NOMBRE_TIPO = {"FACTURA": "Factura", "BOLETA": "Boleta", "NOTA_DEBITO": "Nota de débito", "TICKET": "Ticket",
                "GUIA": "Guía", "DOC_EQUIVALENTE": "Doc. equivalente", "RECIBO": "Recibo", "CUENTA_COBRO": "Cuenta de cobro"}


def _tipo_comprobante(numero: str | None, tiene_igv: bool) -> str:
    if not numero:
        return "Sin comprobante"
    n = numero.strip().upper()
    if n[:1] in ("F", "E") and tiene_igv:
        return "Factura"
    if n[:1] == "B":
        return "Boleta"
    return "Factura" if tiene_igv else "Comprobante"


def _fecha_doc():
    """[v2.2] Fecha del comprobante (emisión) o, en registros antiguos, la de registro."""
    return func.coalesce(MovimientoProveedor.fecha_emision,
                         func.date(func.timezone("America/Lima", MovimientoProveedor.created_at)))


async def registro_compras(neg: UUID, p: Periodo, db: AsyncSession) -> dict:
    d0, d1 = p.desde.astimezone(LIMA).date(), p.hasta.astimezone(LIMA).date()
    filas_db = (await db.execute(
        select(MovimientoProveedor, Proveedor.nombre, Proveedor.ruc)
        .join(Proveedor, Proveedor.id == MovimientoProveedor.proveedor_id)
        .where(MovimientoProveedor.negocio_id == neg, MovimientoProveedor.tipo == TipoMovimientoProveedor.COMPRA,
               MovimientoProveedor.eliminado == False,  # noqa: E712
               _fecha_doc() >= d0, _fecha_doc() < d1 if p.hasta.astimezone(LIMA).time() == datetime.min.time()
               else _fecha_doc() <= d1)
        .order_by(_fecha_doc(), MovimientoProveedor.created_at))).all()
    filas, grav, no_grav, igv_t = [], 0.0, 0.0, 0.0
    for m, prov, ruc in filas_db:
        total = float(m.monto)
        con_igv = bool(m.tiene_igv) and m.monto_igv is not None
        igv = float(m.monto_igv or 0) if con_igv else 0.0
        base = float(m.subtotal_sin_igv) if (con_igv and m.subtotal_sin_igv is not None) else total - igv
        if con_igv:
            grav += base
            igv_t += igv
        else:
            no_grav += base
        tipo = _NOMBRE_TIPO.get(m.tipo_comprobante) or _tipo_comprobante(m.numero_comprobante, con_igv)
        numero = f"{m.serie}-{m.numero}" if m.serie and m.numero else (m.numero or m.numero_comprobante or "—")
        fecha = (datetime.combine(m.fecha_emision, datetime.min.time(), tzinfo=LIMA) if m.fecha_emision
                 else m.created_at.astimezone(LIMA))
        filas.append({"fecha": fecha, "tipo": tipo, "numero": numero, "proveedor": prov, "ruc": ruc or None,
                      "credito_fiscal": con_igv and bool(ruc), "base": r2(base), "igv": r2(igv), "total": r2(total)})
    pagos = (await db.execute(select(func.sum(MovimientoProveedor.monto)).where(
        MovimientoProveedor.negocio_id == neg, MovimientoProveedor.tipo == TipoMovimientoProveedor.PAGO,
        MovimientoProveedor.eliminado == False,  # noqa: E712
        MovimientoProveedor.created_at >= p.desde, MovimientoProveedor.created_at < p.hasta))).scalar()
    compra = func.sum(MovimientoProveedor.monto).filter(MovimientoProveedor.tipo == TipoMovimientoProveedor.COMPRA)
    pago = func.sum(MovimientoProveedor.monto).filter(MovimientoProveedor.tipo == TipoMovimientoProveedor.PAGO)
    c_tot, p_tot = (await db.execute(select(compra, pago).where(
        MovimientoProveedor.negocio_id == neg, MovimientoProveedor.eliminado == False,  # noqa: E712
        MovimientoProveedor.created_at < p.hasta))).one()
    k = await _kardex_por_tipo(neg, p.desde, p.hasta, db)
    al_kardex = k.get(TipoKardex.ENTRADA_COMPRA, 0.0) - k.get(TipoKardex.DEVOLUCION_COMPRA, 0.0)
    return {"filas": filas, "gravadas": r2(grav), "no_gravadas": r2(no_grav), "igv": r2(igv_t),
            "base_total": r2(grav + no_grav), "total": r2(sum(f["total"] for f in filas)),
            "credito_fiscal": r2(sum(f["igv"] for f in filas if f["credito_fiscal"])),
            "pagos_mes": r2(pagos), "por_pagar": r2(float(c_tot or 0) - float(p_tot or 0)),
            "ingresado_kardex": r2(al_kardex)}
