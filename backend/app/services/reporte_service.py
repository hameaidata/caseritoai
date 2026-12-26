"""
Servicio de reportes ejecutivos — estilo contable corporativo.
PDF: reportlab | Excel: openpyxl
"""
import io
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, desc, exists, literal_column

from app.models.cliente import Cliente, MovimientoCliente, EstadoCliente, TipoMovimiento
from app.models.proveedor import Proveedor, MovimientoProveedor, TipoMovimientoProveedor
from app.models.negocio import Negocio
from app.models.venta import Venta, DetalleVenta, EstadoVenta, TipoPago, MetodoPago
from app.models.inventario import Producto

# ── Paleta corporativa ─────────────────────────────────────────────────────────
AZUL_CORP   = "#1E3A5F"   # azul marino oscuro — cabeceras
AZUL_MED    = "#2563EB"   # azul medio — subtítulos
GRIS_CLARO  = "#F8FAFC"   # fondo filas alternas
VERDE       = "#059669"   # valores positivos / ingresos
ROJO        = "#DC2626"   # deudas / valores negativos
GRIS_BORDE  = "#CBD5E1"   # bordes de tabla
GRIS_TEXTO  = "#475569"   # texto secundario


# ══════════════════════════════════════════════════════════════════════════════
# REPORTE INDIVIDUAL POR CLIENTE
# ══════════════════════════════════════════════════════════════════════════════

async def generar_pdf_cliente(cliente_id: UUID, negocio_id: UUID, db: AsyncSession) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph,
        Spacer, HRFlowable, KeepTogether,
    )
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER
    from reportlab.lib import colors

    result = await db.execute(
        select(Cliente, Negocio)
        .join(Negocio, Negocio.id == Cliente.negocio_id)
        .where(Cliente.id == cliente_id, Cliente.negocio_id == negocio_id)
    )
    row = result.first()
    if not row:
        raise ValueError("Cliente no encontrado")
    cliente, negocio = row

    result2 = await db.execute(
        select(MovimientoCliente)
        .where(
            MovimientoCliente.cliente_id == cliente_id,
            MovimientoCliente.eliminado == False,
        )
        .order_by(MovimientoCliente.created_at.desc())
        .limit(200)
    )
    movimientos = result2.scalars().all()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )

    # Estilos
    def estilo(name, **kw):
        return ParagraphStyle(name, **kw)

    st_empresa   = estilo("empresa",   fontName="Helvetica-Bold", fontSize=16, textColor=colors.HexColor(AZUL_CORP))
    st_subtitulo = estilo("subtitulo", fontName="Helvetica",      fontSize=9,  textColor=colors.HexColor(GRIS_TEXTO))
    st_titulo    = estilo("titulo",    fontName="Helvetica-Bold", fontSize=13, textColor=colors.HexColor(AZUL_MED), spaceAfter=4)
    st_normal    = estilo("normal",    fontName="Helvetica",      fontSize=9,  textColor=colors.HexColor(GRIS_TEXTO))
    st_bold      = estilo("bold",      fontName="Helvetica-Bold", fontSize=9,  textColor=colors.HexColor(AZUL_CORP))
    # IMPORTANTE: cualquier texto de largo variable (nombre, descripción)
    # que vaya dentro de una celda de Table DEBE ir envuelto en Paragraph.
    # Un string plano en una celda de reportlab NO hace word-wrap — si no
    # cabe en el ancho de columna, se sale y se superpone con la celda de
    # al lado (esto era el bug de "las letras se superponen").
    st_celda     = estilo("celda",     fontName="Helvetica",      fontSize=8,  textColor=colors.HexColor(GRIS_TEXTO), leading=10)

    elements = []

    # ── Encabezado ─────────────────────────────────────────────────────────────
    hoy = _hoy()
    header_data = [[
        Paragraph(negocio.nombre.upper(), st_empresa),
        Paragraph(f"Generado: {hoy.strftime('%d/%m/%Y')}<br/>Sistema: CaseritoAI", st_subtitulo),
    ]]
    header_table = Table(header_data, colWidths=[11*cm, 5*cm])
    header_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 1.5, colors.HexColor(AZUL_CORP)),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
    ]))
    elements.append(header_table)
    elements.append(Spacer(1, 12))

    # ── Título del documento ───────────────────────────────────────────────────
    elements.append(Paragraph("ESTADO DE CUENTA DEL CLIENTE", st_titulo))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor(GRIS_BORDE)))
    elements.append(Spacer(1, 8))

    # ── Datos del cliente ──────────────────────────────────────────────────────
    saldo = float(cliente.saldo)
    color_saldo = ROJO if saldo > 0 else VERDE
    info_data = [
        ["Cliente:", Paragraph(cliente.nombre, st_celda),      "Código:",  cliente.codigo],
        ["Celular:", cliente.celular,      "Estado:",  cliente.estado.value],
        ["Saldo actual:",
         Paragraph(f'<font color="{color_saldo}"><b>S/{saldo:.2f}</b></font>', st_bold),
         "Movimientos:", str(len(movimientos))],
    ]
    info_table = Table(info_data, colWidths=[3*cm, 6*cm, 3*cm, 4*cm])
    info_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor(GRIS_TEXTO)),
        ("TEXTCOLOR", (2, 0), (2, -1), colors.HexColor(GRIS_TEXTO)),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(GRIS_CLARO)),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.HexColor(GRIS_CLARO), colors.white]),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor(GRIS_BORDE)),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.append(info_table)
    elements.append(Spacer(1, 16))

    # ── Historial de movimientos ───────────────────────────────────────────────
    elements.append(Paragraph("HISTORIAL DE MOVIMIENTOS", st_titulo))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor(GRIS_BORDE)))
    elements.append(Spacer(1, 6))

    mov_data = [["N°", "Fecha", "Hora", "Tipo", "Descripción", "Monto", "Saldo acum."]]
    for i, m in enumerate(movimientos, 1):
        es_fiado = m.tipo == TipoMovimiento.FIADO
        monto_str = f"+S/{float(m.monto):.2f}" if es_fiado else f"-S/{float(m.monto):.2f}"
        mov_data.append([
            str(i),
            m.created_at.strftime("%d/%m/%Y"),
            m.created_at.strftime("%H:%M"),
            "FIADO" if es_fiado else "PAGO",
            Paragraph((m.descripcion or "—")[:120], st_celda),
            monto_str,
            f"S/{float(m.saldo_resultante):.2f}",
        ])

    if len(mov_data) == 1:
        mov_data.append(["", "", "", "Sin movimientos registrados", "", "", ""])

    mov_table = Table(mov_data, colWidths=[0.8*cm, 2.2*cm, 1.5*cm, 1.5*cm, 6*cm, 2*cm, 2.5*cm])
    mov_table.setStyle(TableStyle([
        # Cabecera
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(AZUL_CORP)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        # Filas
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor(GRIS_CLARO)]),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor(GRIS_BORDE)),
        ("ALIGN", (0, 1), (0, -1), "CENTER"),
        ("ALIGN", (5, 1), (6, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
    ]))
    elements.append(mov_table)
    elements.append(Spacer(1, 16))

    # ── Pie de página ──────────────────────────────────────────────────────────
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor(GRIS_BORDE)))
    elements.append(Spacer(1, 4))
    elements.append(Paragraph(
        f"Documento generado por CaseritoAI el {datetime.now(TZ_LIMA).strftime('%d/%m/%Y %H:%M')}. "
        "Este reporte es de uso interno del negocio.",
        st_subtitulo
    ))

    doc.build(elements)
    return buffer.getvalue()


# ══════════════════════════════════════════════════════════════════════════════
# REPORTE GENERAL EJECUTIVO
# ══════════════════════════════════════════════════════════════════════════════

async def generar_reporte_general(
    negocio_id: UUID,
    periodo: str,
    db: AsyncSession,
    formato: str = "pdf",
) -> bytes:
    hoy = _hoy()
    if periodo == "hoy":
        desde = hoy
        periodo_label = f"Hoy — {hoy.strftime('%d/%m/%Y')}"
    elif periodo == "semana":
        desde = hoy - timedelta(days=7)
        periodo_label = f"Últimos 7 días ({desde.strftime('%d/%m/%Y')} — {hoy.strftime('%d/%m/%Y')})"
    else:
        desde = hoy.replace(day=1)
        periodo_label = f"Mes de {hoy.strftime('%B %Y').capitalize()} ({desde.strftime('%d/%m/%Y')} — {hoy.strftime('%d/%m/%Y')})"

    # ── Datos del negocio ──────────────────────────────────────────────────────
    r_neg = await db.execute(select(Negocio).where(Negocio.id == negocio_id))
    negocio = r_neg.scalar_one_or_none()
    nombre_negocio = negocio.nombre if negocio else "Mi Negocio"

    # ── KPIs clientes ──────────────────────────────────────────────────────────
    r = await db.execute(
        select(func.count(), func.sum(Cliente.saldo))
        .where(Cliente.negocio_id == negocio_id, Cliente.estado == EstadoCliente.ACTIVO)
    )
    total_clientes, monto_pendiente = r.first()
    monto_pendiente = float(monto_pendiente or 0)

    r2 = await db.execute(
        select(func.count())
        .where(Cliente.negocio_id == negocio_id, Cliente.estado == EstadoCliente.ACTIVO, Cliente.saldo > 0)
    )
    clientes_con_deuda = r2.scalar()

    # ── Movimientos del periodo (excluye eliminados) ───────────────────────────
    r3 = await db.execute(
        select(func.sum(MovimientoCliente.monto))
        .where(
            MovimientoCliente.negocio_id == negocio_id,
            MovimientoCliente.tipo == TipoMovimiento.FIADO,
            MovimientoCliente.eliminado == False,
            func.date(_local(MovimientoCliente.created_at)) >= desde,
        )
    )
    fiados_periodo = float(r3.scalar() or 0)

    r4 = await db.execute(
        select(func.sum(MovimientoCliente.monto))
        .where(
            MovimientoCliente.negocio_id == negocio_id,
            MovimientoCliente.tipo == TipoMovimiento.PAGO,
            MovimientoCliente.eliminado == False,
            func.date(_local(MovimientoCliente.created_at)) >= desde,
        )
    )
    cobros_periodo = float(r4.scalar() or 0)

    r5 = await db.execute(
        select(func.count())
        .where(
            MovimientoCliente.negocio_id == negocio_id,
            MovimientoCliente.eliminado == False,
            func.date(_local(MovimientoCliente.created_at)) >= desde,
        )
    )
    total_operaciones = r5.scalar()

    # ── Top 10 deudores ────────────────────────────────────────────────────────
    r6 = await db.execute(
        select(Cliente.nombre, Cliente.celular, Cliente.saldo, Cliente.codigo)
        .where(Cliente.negocio_id == negocio_id, Cliente.estado == EstadoCliente.ACTIVO, Cliente.saldo > 0)
        .order_by(desc(Cliente.saldo))
        .limit(10)
    )
    top_deudores = r6.all()

    # ── Proveedores ────────────────────────────────────────────────────────────
    r7 = await db.execute(
        select(func.count(), func.sum(Proveedor.saldo))
        .where(Proveedor.negocio_id == negocio_id, Proveedor.activo.is_not(False))
    )
    total_proveedores, deuda_proveedores = r7.first()
    deuda_proveedores = float(deuda_proveedores or 0)

    r8 = await db.execute(
        select(Proveedor.nombre, Proveedor.saldo)
        .where(Proveedor.negocio_id == negocio_id, Proveedor.activo.is_not(False), Proveedor.saldo > 0)
        .order_by(desc(Proveedor.saldo))
        .limit(5)
    )
    top_proveedores = r8.all()

    # ── Compras del periodo ────────────────────────────────────────────────────
    r9 = await db.execute(
        select(func.sum(MovimientoProveedor.monto))
        .where(
            MovimientoProveedor.negocio_id == negocio_id,
            MovimientoProveedor.tipo == TipoMovimientoProveedor.COMPRA,
            func.date(_local(MovimientoProveedor.created_at)) >= desde,
        )
    )
    compras_periodo = float(r9.scalar() or 0)

    stats = {
        "nombre_negocio": nombre_negocio,
        "periodo_label": periodo_label,
        "hoy": hoy,
        "total_clientes": total_clientes or 0,
        "clientes_con_deuda": clientes_con_deuda or 0,
        "monto_pendiente": monto_pendiente,
        "fiados_periodo": fiados_periodo,
        "cobros_periodo": cobros_periodo,
        "total_operaciones": total_operaciones or 0,
        "top_deudores": top_deudores,
        "total_proveedores": total_proveedores or 0,
        "deuda_proveedores": deuda_proveedores,
        "top_proveedores": top_proveedores,
        "compras_periodo": compras_periodo,
        "balance_periodo": cobros_periodo - fiados_periodo,
    }

    if formato == "excel":
        return _excel_ejecutivo(stats)
    return _pdf_ejecutivo(stats)



# [v2.2] Los reportes van en hora de Perú: Lambda corre en UTC y, de 7 p. m. a medianoche,
# "hoy" (y la venta de esas horas) caía en el día siguiente.
TZ_LIMA = ZoneInfo("America/Lima")


def _hoy() -> date:
    return datetime.now(TZ_LIMA).date()


def _local(col):
    """Columna timestamptz pasada a hora de Lima (para agrupar por día o mes)."""
    return func.timezone(literal_column("'America/Lima'"), col)


def _pdf_ejecutivo(s: dict) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph,
        Spacer, HRFlowable,
    )
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_RIGHT, TA_CENTER
    from reportlab.lib import colors
    from reportlab.graphics.shapes import Drawing
    from reportlab.graphics.charts.barcharts import HorizontalBarChart

    def P(txt, **kw):
        return ParagraphStyle("_", **kw)

    def st(**kw):
        return ParagraphStyle("x", **kw)

    st_empresa   = st(fontName="Helvetica-Bold", fontSize=17, textColor=colors.HexColor(AZUL_CORP))
    st_sub       = st(fontName="Helvetica",      fontSize=8,  textColor=colors.HexColor(GRIS_TEXTO))
    st_seccion   = st(fontName="Helvetica-Bold", fontSize=10, textColor=colors.HexColor(AZUL_CORP), spaceBefore=8, spaceAfter=4)
    st_normal    = st(fontName="Helvetica",      fontSize=9,  textColor=colors.HexColor(GRIS_TEXTO))
    st_kpi_val   = st(fontName="Helvetica-Bold", fontSize=18, textColor=colors.HexColor(AZUL_MED), alignment=TA_CENTER)
    st_kpi_lbl   = st(fontName="Helvetica",      fontSize=7,  textColor=colors.HexColor(GRIS_TEXTO), alignment=TA_CENTER)
    # Ver nota en generar_pdf_cliente(): texto de largo variable en celdas de
    # Table debe ir en Paragraph para que haga word-wrap en vez de
    # superponerse con la celda vecina.
    st_celda     = st(fontName="Helvetica",      fontSize=8,  textColor=colors.HexColor(GRIS_TEXTO), leading=10)

    C = colors.HexColor
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=1.8*cm, rightMargin=1.8*cm, topMargin=2*cm, bottomMargin=2*cm)
    el = []

    def _numero_pagina(canvas, doc_):
        # Numeración de página en el pie — con el análisis financiero nuevo
        # el reporte pasa más seguido de una página, y sin esto no había
        # forma de saber cuántas hojas tenía ni en qué orden imprimirlas.
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(C(GRIS_TEXTO))
        canvas.drawRightString(A4[0] - 1.8*cm, 1.1*cm, f"Página {doc_.page}")
        canvas.restoreState()

    # ── Encabezado ─────────────────────────────────────────────────────────────
    hdr = Table([[
        Paragraph(s["nombre_negocio"].upper(), st_empresa),
        Paragraph(f"REPORTE EJECUTIVO<br/>{s['periodo_label']}<br/>Emitido: {s['hoy'].strftime('%d/%m/%Y')}", st_sub),
    ]], colWidths=[11*cm, 5.2*cm])
    hdr.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 2, C(AZUL_CORP)),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
    ]))
    el.append(hdr)
    el.append(Spacer(1, 14))

    # ── KPIs en tarjetas ───────────────────────────────────────────────────────
    el.append(Paragraph("RESUMEN EJECUTIVO", st_seccion))

    def kpi_cell(valor, label, color=AZUL_MED):
        # fontSize 13 (antes 16) + leading explícito + Spacer entre el valor
        # y la etiqueta: con columnas de solo 2.7cm, un valor de 16pt como
        # "-S/239.50" no entraba en una línea y el word-wrap lo partía en
        # dos ("-S/239.5" / "0"), pisando visualmente la etiqueta de abajo
        # al no haber separación entre los dos Paragraph apilados en la
        # celda. Este era el bug de "los números se superponen con el
        # texto" en el reporte ejecutivo.
        return [
            Paragraph(str(valor), st(fontName="Helvetica-Bold", fontSize=13, leading=15, textColor=C(color), alignment=TA_CENTER)),
            Spacer(1, 3),
            Paragraph(label, st(fontName="Helvetica", fontSize=7, textColor=C(GRIS_TEXTO), alignment=TA_CENTER)),
        ]

    balance = s["balance_periodo"]
    color_bal = VERDE if balance >= 0 else ROJO
    bal_str = f"+S/{balance:.2f}" if balance >= 0 else f"-S/{abs(balance):.2f}"

    kpi_data = [[
        kpi_cell(s["total_clientes"], "Clientes activos"),
        kpi_cell(s["clientes_con_deuda"], "Con deuda pendiente", ROJO),
        kpi_cell(f"S/{s['monto_pendiente']:.2f}", "Total por cobrar", ROJO),
        kpi_cell(f"S/{s['fiados_periodo']:.2f}", "Fiados del periodo", AZUL_MED),
        kpi_cell(f"S/{s['cobros_periodo']:.2f}", "Cobros del periodo", VERDE),
        kpi_cell(bal_str, "Balance del periodo", color_bal),
    ]]

    kpi_table = Table(kpi_data, colWidths=[2.9*cm]*6)
    kpi_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BOX", (0, 0), (0, 0), 0.5, C(GRIS_BORDE)),
        ("BOX", (1, 0), (1, 0), 0.5, C(GRIS_BORDE)),
        ("BOX", (2, 0), (2, 0), 0.5, C(GRIS_BORDE)),
        ("BOX", (3, 0), (3, 0), 0.5, C(GRIS_BORDE)),
        ("BOX", (4, 0), (4, 0), 0.5, C(GRIS_BORDE)),
        ("BOX", (5, 0), (5, 0), 0.5, C(GRIS_BORDE)),
        ("BACKGROUND", (0, 0), (-1, -1), C(GRIS_CLARO)),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    el.append(kpi_table)
    el.append(Spacer(1, 16))

    # ── Top deudores ───────────────────────────────────────────────────────────
    el.append(Paragraph("TOP CLIENTES CON MAYOR DEUDA", st_seccion))
    el.append(HRFlowable(width="100%", thickness=0.4, color=C(GRIS_BORDE)))
    el.append(Spacer(1, 4))

    if s["top_deudores"]:
        deu_data = [["#", "Nombre del cliente", "Celular", "Código", "Deuda pendiente"]]
        for i, d in enumerate(s["top_deudores"], 1):
            deu_data.append([
                str(i),
                Paragraph(d.nombre, st_celda),
                d.celular or "—",
                d.codigo,
                f"S/{float(d.saldo):.2f}",
            ])
        deu_table = Table(deu_data, colWidths=[0.8*cm, 6*cm, 3*cm, 2.5*cm, 3.5*cm])
        deu_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), C(AZUL_CORP)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"),
            ("FONTSIZE", (0, 1), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, C(GRIS_CLARO)]),
            ("GRID", (0, 0), (-1, -1), 0.3, C(GRIS_BORDE)),
            ("ALIGN", (0, 1), (0, -1), "CENTER"),
            ("ALIGN", (4, 1), (4, -1), "RIGHT"),
            ("TEXTCOLOR", (4, 1), (4, -1), C(ROJO)),
            ("FONTNAME", (4, 1), (4, -1), "Helvetica-Bold"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ]))
        el.append(deu_table)
    else:
        el.append(Paragraph("No hay clientes con deuda pendiente.", st_normal))

    el.append(Spacer(1, 16))

    # ── Proveedores ────────────────────────────────────────────────────────────
    el.append(Paragraph("BALANCE DE PROVEEDORES", st_seccion))
    el.append(HRFlowable(width="100%", thickness=0.4, color=C(GRIS_BORDE)))
    el.append(Spacer(1, 4))

    prov_kpi = Table([[
        [Paragraph(str(s["total_proveedores"]), st(fontName="Helvetica-Bold", fontSize=14, textColor=C(AZUL_MED), alignment=TA_CENTER)),
         Paragraph("Proveedores activos", st(fontName="Helvetica", fontSize=7, textColor=C(GRIS_TEXTO), alignment=TA_CENTER))],
        [Paragraph(f"S/{s['deuda_proveedores']:.2f}", st(fontName="Helvetica-Bold", fontSize=14, textColor=C(ROJO), alignment=TA_CENTER)),
         Paragraph("Total que debes a proveedores", st(fontName="Helvetica", fontSize=7, textColor=C(GRIS_TEXTO), alignment=TA_CENTER))],
        [Paragraph(f"S/{s['compras_periodo']:.2f}", st(fontName="Helvetica-Bold", fontSize=14, textColor=C(AZUL_MED), alignment=TA_CENTER)),
         Paragraph("Compras del periodo", st(fontName="Helvetica", fontSize=7, textColor=C(GRIS_TEXTO), alignment=TA_CENTER))],
    ]], colWidths=[5.3*cm, 5.3*cm, 5.3*cm])
    prov_kpi.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BACKGROUND", (0, 0), (-1, -1), C(GRIS_CLARO)),
        ("BOX", (0, 0), (0, 0), 0.5, C(GRIS_BORDE)),
        ("BOX", (1, 0), (1, 0), 0.5, C(GRIS_BORDE)),
        ("BOX", (2, 0), (2, 0), 0.5, C(GRIS_BORDE)),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    el.append(prov_kpi)

    if s["top_proveedores"]:
        el.append(Spacer(1, 8))
        prov_data = [["Proveedor", "Saldo pendiente"]]
        for p in s["top_proveedores"]:
            prov_data.append([Paragraph(p.nombre, st_celda), f"S/{float(p.saldo):.2f}"])
        prov_table = Table(prov_data, colWidths=[12*cm, 4*cm])
        prov_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), C(AZUL_MED)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, C(GRIS_CLARO)]),
            ("GRID", (0, 0), (-1, -1), 0.3, C(GRIS_BORDE)),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("TEXTCOLOR", (1, 1), (1, -1), C(ROJO)),
            ("FONTNAME", (1, 1), (1, -1), "Helvetica-Bold"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ]))
        el.append(prov_table)

    el.append(Spacer(1, 20))

    # ── Análisis financiero: Cuentas por Cobrar vs Cuentas por Pagar ───────────
    # Sección pensada como la presentaría un contador: no solo muestra los
    # dos saldos por separado (ya visibles arriba), sino la POSICIÓN NETA de
    # capital de trabajo comercial (CxC − CxP) y el RATIO DE COBERTURA
    # (CxC / CxP) — cuántas veces lo que te deben tus clientes alcanza para
    # cubrir lo que le debes a tus proveedores. Reutiliza monto_pendiente y
    # deuda_proveedores, ya calculados arriba — no agrega queries nuevas.
    el.append(Paragraph("ANÁLISIS FINANCIERO: CUENTAS POR COBRAR VS POR PAGAR", st_seccion))
    el.append(HRFlowable(width="100%", thickness=0.4, color=C(GRIS_BORDE)))
    el.append(Spacer(1, 8))

    cxc = s["monto_pendiente"]
    cxp = s["deuda_proveedores"]
    posicion_neta = cxc - cxp
    color_posicion = VERDE if posicion_neta >= 0 else ROJO
    ratio_cobertura = (cxc / cxp) if cxp > 0 else None

    # Gráfico de barras horizontal — compara ambos saldos de un vistazo,
    # mismo lenguaje visual (azul = cobrar, rojo = pagar) que el resto del
    # reporte.
    max_valor = max(cxc, cxp, 1)
    drawing = Drawing(430, 85)
    chart = HorizontalBarChart()
    chart.x = 115
    chart.y = 12
    chart.height = 58
    chart.width = 295
    chart.data = [(cxc, cxp)]
    chart.categoryAxis.categoryNames = ['Por cobrar (clientes)', 'Por pagar (proveedores)']
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 8
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = max_valor * 1.2
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 7
    chart.barWidth = 16
    chart.groupSpacing = 14
    chart.bars[(0, 0)].fillColor = C(AZUL_MED)
    chart.bars[(0, 1)].fillColor = C(ROJO)
    drawing.add(chart)
    el.append(drawing)
    el.append(Spacer(1, 10))

    cols_fin = [
        kpi_cell(f"S/{cxc:.2f}", "Por cobrar (CxC)", AZUL_MED),
        kpi_cell(f"S/{cxp:.2f}", "Por pagar (CxP)", ROJO),
        kpi_cell(f"{'+' if posicion_neta >= 0 else '-'}S/{abs(posicion_neta):.2f}", "Posición neta (CxC − CxP)", color_posicion),
    ]
    if ratio_cobertura is not None:
        cols_fin.append(kpi_cell(f"{ratio_cobertura:.2f}x", "Ratio de cobertura (CxC / CxP)", AZUL_MED))

    fin_table = Table([cols_fin], colWidths=[4.2*cm] * len(cols_fin))
    fin_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BACKGROUND", (0, 0), (-1, -1), C(GRIS_CLARO)),
        ("GRID", (0, 0), (-1, -1), 0.5, C(GRIS_BORDE)),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    el.append(fin_table)
    el.append(Spacer(1, 8))

    if cxp > 0:
        if posicion_neta >= 0:
            interpretacion = (
                f"Tus clientes te deben en total S/{cxc:.2f} y tú le debes S/{cxp:.2f} a tus proveedores: "
                f"tu posición comercial es favorable — si cobraras todo lo pendiente, cubrirías "
                f"{ratio_cobertura:.1f} veces tu deuda con proveedores."
            )
        else:
            porcentaje_cubierto = ratio_cobertura * 100
            interpretacion = (
                f"Le debes S/{cxp:.2f} a tus proveedores y tus clientes solo te deben S/{cxc:.2f} en total: "
                f"aunque cobraras todo lo pendiente hoy mismo, solo cubrirías el {porcentaje_cubierto:.0f}% de "
                f"tu deuda con proveedores — vigila tu flujo de caja de cerca."
            )
    else:
        interpretacion = "No tienes deudas pendientes con proveedores registradas en este momento."

    el.append(Paragraph(interpretacion, st_normal))
    el.append(Spacer(1, 16))

    # ── Pie ────────────────────────────────────────────────────────────────────
    el.append(HRFlowable(width="100%", thickness=0.5, color=C(AZUL_CORP)))
    el.append(Spacer(1, 4))
    el.append(Paragraph(
        f"CaseritoAI — Sistema de gestión para bodegas y tiendas | "
        f"Reporte generado el {datetime.now(TZ_LIMA).strftime('%d/%m/%Y a las %H:%M')}",
        st(fontName="Helvetica", fontSize=7, textColor=C(GRIS_TEXTO))
    ))

    doc.build(el, onFirstPage=_numero_pagina, onLaterPages=_numero_pagina)
    return buffer.getvalue()


def _excel_ejecutivo(s: dict) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, numbers
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.page import PageMargins
    from openpyxl.chart import BarChart, Reference

    wb = openpyxl.Workbook()
    MONEDA = '"S/" #,##0.00'  # formato contable en soles, consistente en todo el libro

    def fill(hex_color):
        return PatternFill("solid", fgColor=hex_color.replace("#", ""))

    def border():
        side = Side(style="thin", color="CBD5E1")
        return Border(left=side, right=side, top=side, bottom=side)

    def border_gruesa_abajo():
        # Linea gruesa bajo el bloque de encabezado — asi las hojas quedan
        # con el mismo look que el separador del PDF (LINEBELOW), en vez de
        # depender solo del relleno de color para marcar la seccion.
        return Border(bottom=Side(style="medium", color="1E3A5F"))

    def hdr_font(size=11):
        return Font(bold=True, color="FFFFFF", size=size, name="Calibri")

    def body_font(bold=False, color="475569", size=10):
        return Font(bold=bold, color=color.replace("#", ""), size=size, name="Calibri")

    def preparar_hoja(ws, tab_color):
        # Ocultar la grilla por defecto de Excel: con los bordes propios que
        # ya dibujamos en cada celda, la grilla gris de fondo solo le resta
        # limpieza al look "de reporte" — asi se ve como una hoja de cálculo
        # profesional en vez de una tabla cruda.
        ws.sheet_view.showGridLines = False
        ws.sheet_properties.tabColor = tab_color
        # Configuracion de impresion: muchos negocios imprimen estos reportes
        # para archivarlos o mostrarlos - sin esto salian cortados o en
        # multiples hojas verticales sin necesidad.
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins = PageMargins(left=0.5, right=0.5, top=0.6, bottom=0.6)

    # ── Hoja 1: Resumen Ejecutivo ──────────────────────────────────────────────
    ws = wb.active
    ws.title = "Resumen Ejecutivo"
    preparar_hoja(ws, "1E3A5F")

    # Título
    ws.merge_cells("A1:F1")
    ws["A1"] = s["nombre_negocio"].upper()
    ws["A1"].font = Font(bold=True, size=16, color="1E3A5F", name="Calibri")
    ws["A1"].fill = fill("#F8FAFC")
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 30

    ws.merge_cells("A2:F2")
    ws["A2"] = f"REPORTE EJECUTIVO | {s['periodo_label']}"
    ws["A2"].font = Font(size=10, color="2563EB", name="Calibri")
    ws["A2"].fill = fill("#F8FAFC")

    ws.merge_cells("A3:F3")
    ws["A3"] = f"Generado: {datetime.now(TZ_LIMA).strftime('%d/%m/%Y %H:%M')}"
    ws["A3"].font = Font(size=9, color="94A3B8", name="Calibri")
    ws["A3"].fill = fill("#F8FAFC")
    for col in range(1, 7):
        ws.cell(row=3, column=col).border = border_gruesa_abajo()

    ws.row_dimensions[4].height = 8

    # KPIs
    kpis = [
        ("Clientes activos",        s["total_clientes"],        "1E3A5F", False),
        ("Clientes con deuda",      s["clientes_con_deuda"],    "DC2626", False),
        ("Total por cobrar",        s["monto_pendiente"],       "DC2626", True),
        ("Fiados del periodo",      s["fiados_periodo"],        "2563EB", True),
        ("Cobros del periodo",      s["cobros_periodo"],        "059669", True),
        ("Balance del periodo",     s["balance_periodo"],       "059669" if s["balance_periodo"] >= 0 else "DC2626", True),
    ]
    ws["A5"] = "INDICADORES CLAVE DEL PERIODO"
    ws["A5"].font = Font(bold=True, size=11, color="FFFFFF", name="Calibri")
    ws["A5"].fill = fill("#1E3A5F")
    ws.merge_cells("A5:F5")
    ws["A5"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[5].height = 22

    for col, (label, valor, color, es_monto) in enumerate(kpis, 1):
        col_letter = get_column_letter(col)
        ws[f"{col_letter}6"] = label
        ws[f"{col_letter}6"].font = Font(size=8, color="475569", name="Calibri")
        ws[f"{col_letter}6"].fill = fill("#F8FAFC")
        ws[f"{col_letter}6"].alignment = Alignment(horizontal="center", wrap_text=True)
        ws[f"{col_letter}6"].border = border()

        val_cell = ws[f"{col_letter}7"]
        val_cell.value = round(valor, 2) if es_monto else valor
        val_cell.font = Font(bold=True, size=14, color=color, name="Calibri")
        val_cell.fill = fill("#FFFFFF")
        val_cell.alignment = Alignment(horizontal="center", vertical="center")
        val_cell.border = border()
        if es_monto:
            val_cell.number_format = MONEDA
        ws.row_dimensions[7].height = 28

    # Top deudores
    ws.row_dimensions[9].height = 8
    ws["A10"] = "TOP CLIENTES CON MAYOR DEUDA"
    ws["A10"].font = Font(bold=True, size=11, color="FFFFFF", name="Calibri")
    ws["A10"].fill = fill("#1E3A5F")
    ws.merge_cells("A10:E10")
    ws["A10"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[10].height = 22

    headers = ["#", "Nombre", "Celular", "Código", "Deuda"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=11, column=col, value=h)
        cell.font = Font(bold=True, size=9, color="FFFFFF", name="Calibri")
        cell.fill = fill("#2563EB")
        cell.alignment = Alignment(horizontal="center")
        cell.border = border()

    for i, d in enumerate(s["top_deudores"], 1):
        row = 11 + i
        data = [i, d.nombre, d.celular or "—", d.codigo, round(float(d.saldo), 2)]
        for col, val in enumerate(data, 1):
            cell = ws.cell(row=row, column=col, value=val)
            cell.font = Font(size=9, name="Calibri", bold=(col == 5), color="DC2626" if col == 5 else "374151")
            cell.fill = fill("#F8FAFC" if i % 2 == 0 else "#FFFFFF")
            cell.border = border()
            cell.alignment = Alignment(horizontal="right" if col in [1, 5] else "left")
            if col == 5:
                cell.number_format = MONEDA

    if not s["top_deudores"]:
        ws.merge_cells("A12:E12")
        ws["A12"] = "No hay clientes con deuda pendiente."
        ws["A12"].font = Font(italic=True, size=9, color="94A3B8", name="Calibri")
        ws["A12"].alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[12].height = 20

    # Fija filas 1-11 (encabezado + títulos de la tabla) al desplazarse hacia
    # abajo — util cuando hay varios deudores y el usuario baja en la hoja.
    ws.freeze_panes = "A12"

    # Ajustar anchos
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 15
    ws.column_dimensions["D"].width = 12
    ws.column_dimensions["E"].width = 14
    ws.column_dimensions["F"].width = 14

    # ── Hoja 2: Proveedores ────────────────────────────────────────────────────
    ws2 = wb.create_sheet("Proveedores")
    preparar_hoja(ws2, "2563EB")

    ws2.merge_cells("A1:C1")
    ws2["A1"] = s["nombre_negocio"].upper()
    ws2["A1"].font = Font(bold=True, size=16, color="1E3A5F", name="Calibri")
    ws2["A1"].fill = fill("#F8FAFC")
    ws2["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws2.row_dimensions[1].height = 30

    ws2.merge_cells("A2:C2")
    ws2["A2"] = f"BALANCE DE PROVEEDORES | {s['periodo_label']}"
    ws2["A2"].font = Font(size=10, color="2563EB", name="Calibri")
    ws2["A2"].fill = fill("#F8FAFC")

    ws2.merge_cells("A3:C3")
    ws2["A3"] = f"Generado: {datetime.now(TZ_LIMA).strftime('%d/%m/%Y %H:%M')}"
    ws2["A3"].font = Font(size=9, color="94A3B8", name="Calibri")
    ws2["A3"].fill = fill("#F8FAFC")
    for col in range(1, 4):
        ws2.cell(row=3, column=col).border = border_gruesa_abajo()
    ws2.row_dimensions[4].height = 8

    # KPIs de proveedores (antes solo estaban en el PDF — ahora tambien en
    # Excel, para que ambos formatos muestren la misma informacion completa)
    prov_kpis = [
        ("Proveedores activos",  s["total_proveedores"],  "1E3A5F", False),
        ("Deuda a proveedores",  s["deuda_proveedores"],  "DC2626", True),
        ("Compras del periodo",  s["compras_periodo"],    "2563EB", True),
    ]
    ws2["A5"] = "INDICADORES DE PROVEEDORES"
    ws2["A5"].font = Font(bold=True, size=11, color="FFFFFF", name="Calibri")
    ws2["A5"].fill = fill("#1E3A5F")
    ws2.merge_cells("A5:C5")
    ws2["A5"].alignment = Alignment(horizontal="center", vertical="center")
    ws2.row_dimensions[5].height = 22

    for col, (label, valor, color, es_monto) in enumerate(prov_kpis, 1):
        col_letter = get_column_letter(col)
        ws2[f"{col_letter}6"] = label
        ws2[f"{col_letter}6"].font = Font(size=8, color="475569", name="Calibri")
        ws2[f"{col_letter}6"].fill = fill("#F8FAFC")
        ws2[f"{col_letter}6"].alignment = Alignment(horizontal="center", wrap_text=True)
        ws2[f"{col_letter}6"].border = border()

        val_cell = ws2[f"{col_letter}7"]
        val_cell.value = round(valor, 2) if es_monto else valor
        val_cell.font = Font(bold=True, size=14, color=color, name="Calibri")
        val_cell.fill = fill("#FFFFFF")
        val_cell.alignment = Alignment(horizontal="center", vertical="center")
        val_cell.border = border()
        if es_monto:
            val_cell.number_format = MONEDA
        ws2.row_dimensions[7].height = 28

    ws2.row_dimensions[9].height = 8
    ws2["A10"] = "TOP PROVEEDORES CON MAYOR DEUDA"
    ws2["A10"].font = Font(bold=True, size=11, color="FFFFFF", name="Calibri")
    ws2["A10"].fill = fill("#1E3A5F")
    ws2.merge_cells("A10:C10")
    ws2["A10"].alignment = Alignment(horizontal="center", vertical="center")
    ws2.row_dimensions[10].height = 22

    prov_headers = ["#", "Proveedor", "Deuda pendiente"]
    for col, h in enumerate(prov_headers, 1):
        cell = ws2.cell(row=11, column=col, value=h)
        cell.font = Font(bold=True, size=9, color="FFFFFF", name="Calibri")
        cell.fill = fill("#2563EB")
        cell.border = border()
        cell.alignment = Alignment(horizontal="center")

    for i, p in enumerate(s["top_proveedores"], 1):
        row = 11 + i
        data = [i, p.nombre, round(float(p.saldo), 2)]
        for col, val in enumerate(data, 1):
            cell = ws2.cell(row=row, column=col, value=val)
            cell.font = Font(size=9, name="Calibri", bold=(col == 3), color="DC2626" if col == 3 else "374151")
            cell.fill = fill("#F8FAFC" if i % 2 == 0 else "#FFFFFF")
            cell.border = border()
            cell.alignment = Alignment(horizontal="right" if col in [1, 3] else "left")
            if col == 3:
                cell.number_format = MONEDA

    if not s["top_proveedores"]:
        ws2.merge_cells("A12:C12")
        ws2["A12"] = "No hay proveedores con deuda pendiente."
        ws2["A12"].font = Font(italic=True, size=9, color="94A3B8", name="Calibri")
        ws2["A12"].alignment = Alignment(horizontal="center", vertical="center")
        ws2.row_dimensions[12].height = 20

    ws2.freeze_panes = "A12"

    ws2.column_dimensions["A"].width = 5
    ws2.column_dimensions["B"].width = 35
    ws2.column_dimensions["C"].width = 20

    # ── Hoja 3: Análisis Financiero (CxC vs CxP) ───────────────────────────────
    # Mismo análisis que la sección nueva del PDF: no solo lista los saldos
    # (ya están en las hojas 1 y 2), sino la posición neta de capital de
    # trabajo comercial y el ratio de cobertura, con un gráfico de barras
    # nativo de Excel (se puede editar/mover como cualquier gráfico normal).
    cxc = s["monto_pendiente"]
    cxp = s["deuda_proveedores"]
    posicion_neta = cxc - cxp
    ratio_cobertura = (cxc / cxp) if cxp > 0 else None

    ws3 = wb.create_sheet("Análisis Financiero")
    preparar_hoja(ws3, "DC2626")

    ws3.merge_cells("A1:D1")
    ws3["A1"] = s["nombre_negocio"].upper()
    ws3["A1"].font = Font(bold=True, size=16, color="1E3A5F", name="Calibri")
    ws3["A1"].fill = fill("#F8FAFC")
    ws3["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws3.row_dimensions[1].height = 30

    ws3.merge_cells("A2:D2")
    ws3["A2"] = f"CUENTAS POR COBRAR VS POR PAGAR | {s['periodo_label']}"
    ws3["A2"].font = Font(size=10, color="2563EB", name="Calibri")
    ws3["A2"].fill = fill("#F8FAFC")

    ws3.merge_cells("A3:D3")
    ws3["A3"] = f"Generado: {datetime.now(TZ_LIMA).strftime('%d/%m/%Y %H:%M')}"
    ws3["A3"].font = Font(size=9, color="94A3B8", name="Calibri")
    ws3["A3"].fill = fill("#F8FAFC")
    for col in range(1, 5):
        ws3.cell(row=3, column=col).border = border_gruesa_abajo()
    ws3.row_dimensions[4].height = 8

    fin_kpis = [
        ("Por cobrar (CxC)",              cxc,            "2563EB", True),
        ("Por pagar (CxP)",                cxp,            "DC2626", True),
        ("Posición neta (CxC - CxP)",      posicion_neta,  "059669" if posicion_neta >= 0 else "DC2626", True),
        ("Ratio de cobertura (CxC/CxP)",   ratio_cobertura if ratio_cobertura is not None else 0, "1E3A5F", False),
    ]
    ws3["A5"] = "INDICADORES DE POSICIÓN COMERCIAL"
    ws3["A5"].font = Font(bold=True, size=11, color="FFFFFF", name="Calibri")
    ws3["A5"].fill = fill("#1E3A5F")
    ws3.merge_cells("A5:D5")
    ws3["A5"].alignment = Alignment(horizontal="center", vertical="center")
    ws3.row_dimensions[5].height = 22

    for col, (label, valor, color, es_monto) in enumerate(fin_kpis, 1):
        col_letter = get_column_letter(col)
        ws3[f"{col_letter}6"] = label
        ws3[f"{col_letter}6"].font = Font(size=8, color="475569", name="Calibri")
        ws3[f"{col_letter}6"].fill = fill("#F8FAFC")
        ws3[f"{col_letter}6"].alignment = Alignment(horizontal="center", wrap_text=True)
        ws3[f"{col_letter}6"].border = border()

        val_cell = ws3[f"{col_letter}7"]
        if label.startswith("Ratio"):
            val_cell.value = round(valor, 2) if ratio_cobertura is not None else "N/A"
            if ratio_cobertura is not None:
                val_cell.number_format = '0.00"x"'
        else:
            val_cell.value = round(valor, 2)
            val_cell.number_format = MONEDA
        val_cell.font = Font(bold=True, size=14, color=color, name="Calibri")
        val_cell.fill = fill("#FFFFFF")
        val_cell.alignment = Alignment(horizontal="center", vertical="center")
        val_cell.border = border()
        ws3.row_dimensions[7].height = 28

    # Tabla base para el gráfico de barras
    ws3.row_dimensions[9].height = 8
    ws3["A10"] = "Concepto"
    ws3["B10"] = "Monto"
    for cell in (ws3["A10"], ws3["B10"]):
        cell.font = Font(bold=True, size=9, color="FFFFFF", name="Calibri")
        cell.fill = fill("#2563EB")
        cell.border = border()
        cell.alignment = Alignment(horizontal="center")

    ws3["A11"] = "Por cobrar (clientes)"
    ws3["B11"] = round(cxc, 2)
    ws3["A12"] = "Por pagar (proveedores)"
    ws3["B12"] = round(cxp, 2)
    for row in (11, 12):
        ws3[f"A{row}"].font = Font(size=9, name="Calibri", color="374151")
        ws3[f"A{row}"].border = border()
        ws3[f"B{row}"].font = Font(size=9, name="Calibri", bold=True, color="374151")
        ws3[f"B{row}"].number_format = MONEDA
        ws3[f"B{row}"].border = border()

    chart = BarChart()
    chart.type = "bar"  # horizontal, mismo criterio visual que el PDF
    chart.title = "Cuentas por cobrar vs por pagar"
    chart.y_axis.title = None
    chart.x_axis.title = None
    chart.legend = None
    datos_grafico = Reference(ws3, min_col=2, min_row=10, max_row=12)
    categorias = Reference(ws3, min_col=1, min_row=11, max_row=12)
    chart.add_data(datos_grafico, titles_from_data=True)
    chart.set_categories(categorias)
    chart.width = 15
    chart.height = 8
    ws3.add_chart(chart, "D10")

    # Interpretación en texto plano — mismo criterio que el PDF.
    if cxp > 0:
        if posicion_neta >= 0:
            interpretacion = (
                f"Tus clientes te deben en total S/{cxc:.2f} y tú le debes S/{cxp:.2f} a tus proveedores: "
                f"posición favorable, cobrando todo lo pendiente cubrirías {ratio_cobertura:.1f} veces tu "
                f"deuda con proveedores."
            )
        else:
            interpretacion = (
                f"Le debes S/{cxp:.2f} a tus proveedores y tus clientes solo te deben S/{cxc:.2f}: "
                f"aunque cobraras todo lo pendiente, cubrirías solo el {(ratio_cobertura * 100):.0f}% de tu "
                f"deuda con proveedores — vigila tu flujo de caja."
            )
    else:
        interpretacion = "No tienes deudas pendientes con proveedores registradas en este momento."

    ws3.merge_cells("A22:F24")
    ws3["A22"] = interpretacion
    ws3["A22"].font = Font(italic=True, size=10, color="475569", name="Calibri")
    ws3["A22"].alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

    ws3.column_dimensions["A"].width = 26
    ws3.column_dimensions["B"].width = 16
    ws3.column_dimensions["C"].width = 4
    ws3.column_dimensions["D"].width = 16

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ══════════════════════════════════════════════════════════════════════════════
# DASHBOARDS DE LA PESTAÑA REPORTES — Resumen / Fiados / Inventario / Resultados
# Filtrables por período (hoy/semana/mes), exportables a PDF y Excel.
#
# Cálculo EN VIVO sobre las tablas operativas (mismo criterio que
# generar_reporte_general de arriba) — NO depende de las tablas reporte_* ni
# de los stored procedures de la migración 0008 (sp_refrescar_reporte_*).
# Esas tablas están pensadas para analítica pesada a futuro pero requieren un
# mecanismo de refresco (cron o trigger) que todavía no existe en producción;
# calcular en vivo aquí evita depender de un refresco que podría no haber
# corrido nunca, y es consistente con cómo ya funciona /reportes/general.
# ══════════════════════════════════════════════════════════════════════════════

def _rango_periodo(periodo: str) -> tuple[datetime, datetime, datetime, datetime, str]:
    """(desde, hasta_exclusiva, desde_periodo_anterior, hasta_anterior_exclusiva, etiqueta).

    El período anterior es el mismo largo que el elegido, inmediatamente antes
    — así "Hoy" se compara contra ayer, "Semana" contra los 7 días previos, y
    "Mes" contra la misma cantidad de días transcurridos del mes anterior
    (comparación justa cuando el mes en curso no ha terminado).
    """
    hoy = _hoy()
    if periodo == "hoy":
        desde = datetime.combine(hoy, datetime.min.time(), tzinfo=TZ_LIMA)
        hasta = desde + timedelta(days=1)
        desde_ant = desde - timedelta(days=1)
        hasta_ant = desde
        label = f"Hoy — {hoy.strftime('%d/%m/%Y')}"
    elif periodo == "semana":
        desde_d = hoy - timedelta(days=6)
        desde = datetime.combine(desde_d, datetime.min.time(), tzinfo=TZ_LIMA)
        hasta = datetime.combine(hoy, datetime.min.time(), tzinfo=TZ_LIMA) + timedelta(days=1)
        desde_ant = desde - timedelta(days=7)
        hasta_ant = desde
        label = f"Últimos 7 días ({desde_d.strftime('%d/%m/%Y')} — {hoy.strftime('%d/%m/%Y')})"
    else:  # mes
        primer_dia = hoy.replace(day=1)
        desde = datetime.combine(primer_dia, datetime.min.time(), tzinfo=TZ_LIMA)
        hasta = datetime.combine(hoy, datetime.min.time(), tzinfo=TZ_LIMA) + timedelta(days=1)
        dias_transcurridos = (hoy - primer_dia).days + 1
        mes_ant_fin = primer_dia - timedelta(days=1)
        mes_ant_inicio = mes_ant_fin.replace(day=1)
        desde_ant = datetime.combine(mes_ant_inicio, datetime.min.time(), tzinfo=TZ_LIMA)
        hasta_ant = desde_ant + timedelta(days=dias_transcurridos)
        # Nombre del mes en español a mano — ver nota sobre locale en
        # datos_resultados() más abajo (MESES_ABREV).
        MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                 "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
        label = f"Mes de {MESES[hoy.month - 1].capitalize()} {hoy.year} ({primer_dia.strftime('%d/%m/%Y')} — {hoy.strftime('%d/%m/%Y')})"
    return desde, hasta, desde_ant, hasta_ant, label


async def _nombre_negocio(negocio_id: UUID, db: AsyncSession) -> str:
    r = await db.execute(select(Negocio.nombre).where(Negocio.id == negocio_id))
    return r.scalar_one_or_none() or "Mi Negocio"


# ── 1. Resumen diario ──────────────────────────────────────────────────────

def _fiado_directo_filtro():
    """True cuando el MovimientoCliente FIADO NO está vinculado a ninguna Venta.

    Pedido explícito del negocio: un fiado registrado directo desde la ficha
    del cliente (pantalla Fiados/Clientes, sin pasar por Ventas) es una venta
    igual — antes NO se contaba en Resumen porque solo se miraba la tabla
    Venta, y para un negocio que fía todo por Clientes eso hacía que
    venta_total saliera en S/0.00 aunque sí hubiera actividad real.
    Se excluyen los fiados que SÍ vienen de Ventas → Crédito (Venta.
    movimiento_fiado_id apunta a ellos) para no contarlos dos veces: esos ya
    están sumados en Venta.total.
    """
    return ~(
        select(Venta.id).where(Venta.movimiento_fiado_id == MovimientoCliente.id).exists()
    )


async def _fiados_directos(negocio_id: UUID, d1: datetime, d2: datetime, db: AsyncSession):
    """(cantidad, monto_total, set(cliente_id)) de fiados directos en [d1, d2)."""
    r = await db.execute(
        select(func.count(), func.sum(MovimientoCliente.monto))
        .where(MovimientoCliente.negocio_id == negocio_id, MovimientoCliente.tipo == TipoMovimiento.FIADO,
               MovimientoCliente.eliminado == False,
               MovimientoCliente.created_at >= d1, MovimientoCliente.created_at < d2,
               _fiado_directo_filtro())
    )
    cant, monto = r.first()
    cant = cant or 0
    monto = float(monto or 0)

    r_cli = await db.execute(
        select(func.distinct(MovimientoCliente.cliente_id))
        .where(MovimientoCliente.negocio_id == negocio_id, MovimientoCliente.tipo == TipoMovimiento.FIADO,
               MovimientoCliente.eliminado == False,
               MovimientoCliente.created_at >= d1, MovimientoCliente.created_at < d2,
               _fiado_directo_filtro())
    )
    clientes = {c for c in r_cli.scalars().all() if c is not None}
    return cant, monto, clientes


async def datos_resumen(negocio_id: UUID, periodo: str, db: AsyncSession) -> dict:
    desde, hasta, desde_ant, hasta_ant, label = _rango_periodo(periodo)
    nombre_negocio = await _nombre_negocio(negocio_id, db)

    r = await db.execute(
        select(func.count(), func.sum(Venta.total))
        .where(Venta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
               Venta.created_at >= desde, Venta.created_at < hasta)
    )
    cant_venta, venta_total_venta = r.first()
    cant_venta = cant_venta or 0
    venta_total_venta = float(venta_total_venta or 0)

    cant_fd, monto_fd, clientes_fd = await _fiados_directos(negocio_id, desde, hasta, db)

    cant = cant_venta + cant_fd
    venta_total = venta_total_venta + monto_fd
    ticket_prom = round(venta_total / cant, 2) if cant else 0.0

    r_ant = await db.execute(
        select(func.sum(Venta.total))
        .where(Venta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
               Venta.created_at >= desde_ant, Venta.created_at < hasta_ant)
    )
    venta_total_ant_venta = float(r_ant.scalar() or 0)
    _, monto_fd_ant, _ = await _fiados_directos(negocio_id, desde_ant, hasta_ant, db)
    venta_total_ant = venta_total_ant_venta + monto_fd_ant
    variacion_pct = round(((venta_total - venta_total_ant) / venta_total_ant) * 100, 1) if venta_total_ant > 0 else None

    r_cli = await db.execute(
        select(func.distinct(Venta.cliente_id))
        .where(Venta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
               Venta.created_at >= desde, Venta.created_at < hasta, Venta.cliente_id.isnot(None))
    )
    clientes_venta = {c for c in r_cli.scalars().all() if c is not None}
    clientes_atendidos = len(clientes_venta | clientes_fd)

    # [v2.2] Por las partes reales del pago (pago dividido y fiado parcial)
    from app.models.venta import PagoVenta
    r_mp = await db.execute(
        select(PagoVenta.metodo, func.sum(PagoVenta.monto))
        .join(Venta, Venta.id == PagoVenta.venta_id)
        .where(Venta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
               Venta.created_at >= desde, Venta.created_at < hasta)
        .group_by(PagoVenta.metodo)
    )
    # "Fiado (crédito)" agrupa TODO lo que no se cobra al momento: ventas a
    # crédito hechas desde Ventas + fiados directos desde Clientes. Así el
    # desglose de métodos de pago siempre suma 100% de venta_total, sin
    # importar por cuál pantalla se haya registrado el fiado.
    baldes = {"Efectivo": 0.0, "Yape / Plin": 0.0, "Tarjeta": 0.0, "Mixto": 0.0, "Fiado (crédito)": 0.0}
    for metodo, monto in r_mp.all():
        monto = float(monto or 0)
        if metodo == "FIADO":
            baldes["Fiado (crédito)"] += monto
        elif metodo == "EFECTIVO":
            baldes["Efectivo"] += monto
        elif metodo in ("YAPE", "PLIN"):
            baldes["Yape / Plin"] += monto
        elif metodo in ("TARJETA", "IZIPAY"):
            baldes["Tarjeta"] += monto
        else:
            baldes["Mixto"] += monto       # ventas antiguas registradas como "Mixto"
    baldes["Fiado (crédito)"] += monto_fd
    total_metodos = sum(baldes.values()) or 1
    metodos_pago = [
        {"metodo": k, "monto": round(v, 2), "pct": round(v * 100 / total_metodos, 1)}
        for k, v in baldes.items()
        if v > 0 or k != "Fiado (crédito)" or monto_fd > 0
    ]

    hoy = _hoy()
    hace_7 = hoy - timedelta(days=6)
    desde_7 = datetime.combine(hace_7, datetime.min.time(), tzinfo=TZ_LIMA)
    hasta_7 = datetime.combine(hoy, datetime.min.time(), tzinfo=TZ_LIMA) + timedelta(days=1)
    r_serie = await db.execute(
        select(func.date(_local(Venta.created_at)), func.sum(Venta.total))
        .where(Venta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
               func.date(_local(Venta.created_at)) >= hace_7)
        .group_by(func.date(_local(Venta.created_at)))
    )
    mapa_serie = {d: float(v or 0) for d, v in r_serie.all()}

    r_serie_fd = await db.execute(
        select(func.date(_local(MovimientoCliente.created_at)), func.sum(MovimientoCliente.monto))
        .where(MovimientoCliente.negocio_id == negocio_id, MovimientoCliente.tipo == TipoMovimiento.FIADO,
               MovimientoCliente.eliminado == False,
               MovimientoCliente.created_at >= desde_7, MovimientoCliente.created_at < hasta_7,
               _fiado_directo_filtro())
        .group_by(func.date(_local(MovimientoCliente.created_at)))
    )
    mapa_serie_fd = {d: float(v or 0) for d, v in r_serie_fd.all()}

    serie_7dias = [
        {
            "fecha": (hace_7 + timedelta(days=i)).isoformat(),
            "venta": round(
                mapa_serie.get(hace_7 + timedelta(days=i), 0.0) + mapa_serie_fd.get(hace_7 + timedelta(days=i), 0.0), 2
            ),
        }
        for i in range(7)
    ]

    # Producto estrella: solo mira DetalleVenta (líneas de producto) porque un
    # fiado directo desde Clientes no siempre tiene un producto/cantidad
    # asociado (ver clientes.py: producto_id es opcional). Es una limitación
    # conocida — el monto total de venta sí incluye los fiados directos.
    r_prod = await db.execute(
        select(DetalleVenta.descripcion, func.sum(DetalleVenta.cantidad), func.sum(DetalleVenta.subtotal))
        .join(Venta, Venta.id == DetalleVenta.venta_id)
        .where(DetalleVenta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
               Venta.created_at >= desde, Venta.created_at < hasta)
        .group_by(DetalleVenta.descripcion)
        .order_by(desc(func.sum(DetalleVenta.subtotal)))
        .limit(1)
    )
    fila_prod = r_prod.first()
    producto_estrella = None
    if fila_prod:
        nombre, unidades, ingresos = fila_prod
        producto_estrella = {"nombre": nombre, "unidades": float(unidades or 0), "ingresos": round(float(ingresos or 0), 2)}

    return {
        "nombre_negocio": nombre_negocio,
        "periodo_label": label,
        "venta_total": round(venta_total, 2),
        "cantidad_transacciones": cant,
        "variacion_pct": variacion_pct,
        "ticket_promedio": ticket_prom,
        "clientes_atendidos": clientes_atendidos,
        "metodos_pago": metodos_pago,
        "serie_7dias": serie_7dias,
        "producto_estrella": producto_estrella,
    }


# ── 2. Fiados / cuentas por cobrar ─────────────────────────────────────────

async def datos_fiados(negocio_id: UUID, periodo: str, db: AsyncSession) -> dict:
    desde, hasta, desde_ant, hasta_ant, label = _rango_periodo(periodo)
    nombre_negocio = await _nombre_negocio(negocio_id, db)

    r = await db.execute(
        select(func.count(), func.sum(Cliente.saldo))
        .where(Cliente.negocio_id == negocio_id, Cliente.estado == EstadoCliente.ACTIVO, Cliente.saldo > 0)
    )
    num_deudores, total_por_cobrar = r.first()
    num_deudores = num_deudores or 0
    total_por_cobrar = float(total_por_cobrar or 0)

    r2 = await db.execute(
        select(func.sum(MovimientoCliente.monto))
        .where(MovimientoCliente.negocio_id == negocio_id, MovimientoCliente.tipo == TipoMovimiento.PAGO,
               MovimientoCliente.eliminado == False,
               MovimientoCliente.created_at >= desde, MovimientoCliente.created_at < hasta)
    )
    cobrado_periodo = float(r2.scalar() or 0)

    r3 = await db.execute(
        select(Cliente.id, Cliente.nombre, Cliente.celular, Cliente.saldo)
        .where(Cliente.negocio_id == negocio_id, Cliente.estado == EstadoCliente.ACTIVO, Cliente.saldo > 0)
        .order_by(desc(Cliente.saldo))
    )
    deudores = r3.all()

    # Antigüedad de la deuda: días desde el último movimiento de tipo FIADO
    # de cada cliente — proxy razonable de "hace cuánto no se mueve esta
    # deuda" sin tener que rastrear qué fiado puntual sigue sin pagar.
    ultimos_fiados = {}
    ids = [d.id for d in deudores]
    if ids:
        r4 = await db.execute(
            select(MovimientoCliente.cliente_id, func.max(MovimientoCliente.created_at))
            .where(MovimientoCliente.cliente_id.in_(ids), MovimientoCliente.tipo == TipoMovimiento.FIADO,
                   MovimientoCliente.eliminado == False)
            .group_by(MovimientoCliente.cliente_id)
        )
        ultimos_fiados = {cid: fecha for cid, fecha in r4.all()}

    hoy = _hoy()
    clientes_lista = []
    en_riesgo = 0
    for d in deudores:
        ultimo = ultimos_fiados.get(d.id)
        dias = (hoy - ultimo.date()).days if ultimo else 0
        if dias > 30:
            semaforo = "ROJO"
            en_riesgo += 1
        elif dias >= 15:
            semaforo = "AMARILLO"
        else:
            semaforo = "VERDE"
        clientes_lista.append({
            "id": str(d.id), "nombre": d.nombre, "celular": d.celular,
            "monto": round(float(d.saldo), 2), "dias_antiguedad": dias, "semaforo": semaforo,
        })

    return {
        "nombre_negocio": nombre_negocio,
        "periodo_label": label,
        "total_por_cobrar": round(total_por_cobrar, 2),
        "num_deudores": num_deudores,
        "en_riesgo": en_riesgo,
        "cobrado_periodo": round(cobrado_periodo, 2),
        "clientes": clientes_lista[:50],
    }


# ── 3. Inventario y valorización ───────────────────────────────────────────

async def datos_inventario(negocio_id: UUID, periodo: str, db: AsyncSession) -> dict:
    desde, hasta, _, _, label = _rango_periodo(periodo)
    nombre_negocio = await _nombre_negocio(negocio_id, db)

    r = await db.execute(
        select(func.count(), func.sum(Producto.stock_actual * Producto.costo_promedio))
        .where(Producto.negocio_id == negocio_id, Producto.activo == True)
    )
    total_productos, valor_stock = r.first()
    total_productos = total_productos or 0
    valor_stock = float(valor_stock or 0)

    r2 = await db.execute(
        select(Producto.nombre, Producto.stock_actual, Producto.stock_minimo)
        .where(Producto.negocio_id == negocio_id, Producto.activo == True,
               Producto.stock_actual < Producto.stock_minimo)
        .order_by(Producto.stock_actual / func.nullif(Producto.stock_minimo, 0.0))
    )
    criticos = r2.all()

    r3 = await db.execute(
        select(Producto.nombre, Producto.stock_actual, Producto.stock_minimo)
        .where(Producto.negocio_id == negocio_id, Producto.activo == True,
               Producto.stock_actual >= Producto.stock_minimo,
               Producto.stock_actual < Producto.stock_minimo * 1.5)
        .order_by(Producto.stock_actual / func.nullif(Producto.stock_minimo, 0.0))
    )
    bajos = r3.all()

    alertas = (
        [{"nombre": p.nombre, "stock": float(p.stock_actual or 0), "minimo": float(p.stock_minimo or 0), "estado": "CRITICO"} for p in criticos]
        + [{"nombre": p.nombre, "stock": float(p.stock_actual or 0), "minimo": float(p.stock_minimo or 0), "estado": "BAJO"} for p in bajos]
    )[:15]

    # Clasificación ABC (Pareto) sobre los ingresos del período seleccionado.
    r4 = await db.execute(
        select(DetalleVenta.producto_id, func.sum(DetalleVenta.subtotal))
        .join(Venta, Venta.id == DetalleVenta.venta_id)
        .where(DetalleVenta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
               Venta.created_at >= desde, Venta.created_at < hasta, DetalleVenta.producto_id.isnot(None))
        .group_by(DetalleVenta.producto_id)
    )
    ingresos_por_producto = sorted((float(ing or 0) for _, ing in r4.all()), reverse=True)
    total_ingresos = sum(ingresos_por_producto) or 1
    acumulado = 0.0
    conteo_a = conteo_b = conteo_c = 0
    for v in ingresos_por_producto:
        acumulado += v
        pct = acumulado * 100 / total_ingresos
        if pct <= 80:
            conteo_a += 1
        elif pct <= 95:
            conteo_b += 1
        else:
            conteo_c += 1
    n_vendidos = len(ingresos_por_producto) or 1
    valores_a = ingresos_por_producto[:conteo_a]
    valores_b = ingresos_por_producto[conteo_a:conteo_a + conteo_b]
    valores_c = ingresos_por_producto[conteo_a + conteo_b:]
    abc = [
        {"clase": "A", "pct_productos": round(conteo_a * 100 / n_vendidos, 1), "pct_venta": round(sum(valores_a) * 100 / total_ingresos, 1)},
        {"clase": "B", "pct_productos": round(conteo_b * 100 / n_vendidos, 1), "pct_venta": round(sum(valores_b) * 100 / total_ingresos, 1)},
        {"clase": "C", "pct_productos": round(conteo_c * 100 / n_vendidos, 1), "pct_venta": round(sum(valores_c) * 100 / total_ingresos, 1)},
    ]

    return {
        "nombre_negocio": nombre_negocio,
        "periodo_label": label,
        "valor_total_stock": round(valor_stock, 2),
        "total_productos": total_productos,
        "productos_criticos": len(criticos),
        "alertas": alertas,
        "abc": abc,
    }


# ── 4. Contabilidad y resultados (P&L) ─────────────────────────────────────

async def datos_resultados(negocio_id: UUID, periodo: str, db: AsyncSession) -> dict:
    desde, hasta, desde_ant, hasta_ant, label = _rango_periodo(periodo)
    nombre_negocio = await _nombre_negocio(negocio_id, db)

    async def _ingresos_costo(d1, d2):
        r_i = await db.execute(
            select(func.sum(Venta.total - Venta.monto_fiado))   # [v2.2] sin la parte al fiado
            .where(Venta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
                   Venta.tipo_pago == TipoPago.CONTADO, Venta.created_at >= d1, Venta.created_at < d2)
        )
        ingresos = float(r_i.scalar() or 0)
        r_c = await db.execute(
            select(func.sum(DetalleVenta.cantidad * DetalleVenta.costo_unitario))
            .join(Venta, Venta.id == DetalleVenta.venta_id)
            .where(DetalleVenta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
                   Venta.tipo_pago == TipoPago.CONTADO, Venta.created_at >= d1, Venta.created_at < d2)
        )
        costo = float(r_c.scalar() or 0)
        return ingresos, costo

    ingresos, costo_ventas = await _ingresos_costo(desde, hasta)
    utilidad_bruta = ingresos - costo_ventas
    margen_pct = round(utilidad_bruta * 100 / ingresos, 1) if ingresos > 0 else None

    r3 = await db.execute(
        select(func.sum(MovimientoCliente.monto))
        .where(MovimientoCliente.negocio_id == negocio_id, MovimientoCliente.tipo == TipoMovimiento.PAGO,
               MovimientoCliente.eliminado == False,
               MovimientoCliente.created_at >= desde, MovimientoCliente.created_at < hasta)
    )
    cobros_fiado = float(r3.scalar() or 0)

    ingresos_ant, costo_ant = await _ingresos_costo(desde_ant, hasta_ant)
    utilidad_ant = ingresos_ant - costo_ant
    variacion_pct = round((utilidad_bruta - utilidad_ant) * 100 / utilidad_ant, 1) if utilidad_ant > 0 else None

    # Tendencia de los últimos 6 meses (incluye el mes en curso) — siempre se
    # muestra completa, sin importar el período elegido en los filtros.
    hoy = _hoy()
    year, month = hoy.year, hoy.month - 5
    while month <= 0:
        month += 12
        year -= 1
    primer_mes = date(year, month, 1)
    # BUG corregido: Venta.created_at es TIMESTAMP WITH TIME ZONE. Comparar esa
    # columna directamente contra un objeto `date` (no `datetime`) hace que
    # asyncpg rechace el parámetro antes de ejecutar la query (DataError), lo
    # que tumbaba TODO el endpoint de Resultados con cualquier período — por
    # eso la pestaña mostraba "no se pudo cargar" siempre. `func.date()` en
    # datos_resumen()/datos_inventario() no tenía este problema porque ahí se
    # compara contra la columna ya truncada a DATE, no contra la columna cruda.
    primer_mes_dt = datetime.combine(primer_mes, datetime.min.time(), tzinfo=TZ_LIMA)

    r_ing = await db.execute(
        select(func.date_trunc(literal_column("'month'"), _local(Venta.created_at)), func.sum(Venta.total - Venta.monto_fiado))
        .where(Venta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
               Venta.tipo_pago == TipoPago.CONTADO, Venta.created_at >= primer_mes_dt)
        .group_by(func.date_trunc(literal_column("'month'"), _local(Venta.created_at)))
    )
    ingresos_mes = {m.date(): float(v or 0) for m, v in r_ing.all()}

    r_costo = await db.execute(
        select(func.date_trunc(literal_column("'month'"), _local(Venta.created_at)), func.sum(DetalleVenta.cantidad * DetalleVenta.costo_unitario))
        .join(Venta, Venta.id == DetalleVenta.venta_id)
        .where(DetalleVenta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA,
               Venta.tipo_pago == TipoPago.CONTADO, Venta.created_at >= primer_mes_dt)
        .group_by(func.date_trunc(literal_column("'month'"), _local(Venta.created_at)))
    )
    costo_mes = {m.date(): float(v or 0) for m, v in r_costo.all()}

    # Meses en español a mano — strftime("%b") depende del locale del sistema
    # operativo, y el runtime de Lambda normalmente corre en locale "C"
    # (inglés) salvo que se configure explícitamente es_PE, algo que no está
    # garantizado en el entorno de despliegue actual.
    MESES_ABREV = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

    tendencia = []
    cursor = primer_mes
    for _ in range(6):
        ing = ingresos_mes.get(cursor, 0.0)
        cst = costo_mes.get(cursor, 0.0)
        tendencia.append({"mes": MESES_ABREV[cursor.month - 1], "utilidad": round(ing - cst, 2)})
        if cursor.month == 12:
            cursor = cursor.replace(year=cursor.year + 1, month=1)
        else:
            cursor = cursor.replace(month=cursor.month + 1)

    return {
        "nombre_negocio": nombre_negocio,
        "periodo_label": label,
        "ingresos": round(ingresos, 2),
        "costo_ventas": round(costo_ventas, 2),
        "utilidad_bruta": round(utilidad_bruta, 2),
        "margen_pct": margen_pct,
        "variacion_pct": variacion_pct,
        "cobros_fiado": round(cobros_fiado, 2),
        "tendencia_6meses": tendencia,
    }


# ── Generadores genéricos de PDF / Excel para los 4 dashboards ────────────
# Mismo layout en los 4: encabezado, fila de KPIs, tabla principal y nota.
# Evita repetir 4 veces el boilerplate de reportlab/openpyxl que ya existe
# arriba para el reporte ejecutivo.

def _pdf_dashboard(nombre_negocio: str, titulo: str, periodo_label: str,
                    kpis: list[dict], tabla_headers: list[str] | None,
                    tabla_rows: list[list] | None, tabla_col_widths=None,
                    nota: str | None = None) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib import colors

    C = colors.HexColor
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=2 * cm, bottomMargin=2 * cm)
    el = []

    def st(**kw):
        return ParagraphStyle("x", **kw)

    st_empresa = st(fontName="Helvetica-Bold", fontSize=17, textColor=C(AZUL_CORP))
    st_sub = st(fontName="Helvetica", fontSize=8, textColor=C(GRIS_TEXTO))
    st_seccion = st(fontName="Helvetica-Bold", fontSize=10, textColor=C(AZUL_CORP), spaceBefore=8, spaceAfter=4)
    st_normal = st(fontName="Helvetica", fontSize=9, textColor=C(GRIS_TEXTO))
    st_celda = st(fontName="Helvetica", fontSize=8, textColor=C(GRIS_TEXTO), leading=10)

    hdr = Table([[
        Paragraph(nombre_negocio.upper(), st_empresa),
        Paragraph(f"{titulo}<br/>{periodo_label}<br/>Emitido: {_hoy().strftime('%d/%m/%Y')}", st_sub),
    ]], colWidths=[11 * cm, 5.2 * cm])
    hdr.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 2, C(AZUL_CORP)),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
    ]))
    el.append(hdr)
    el.append(Spacer(1, 14))

    def kpi_cell(valor, label, color):
        return [
            Paragraph(str(valor), st(fontName="Helvetica-Bold", fontSize=13, leading=15, textColor=C(color), alignment=TA_CENTER)),
            Spacer(1, 3),
            Paragraph(label, st(fontName="Helvetica", fontSize=7, textColor=C(GRIS_TEXTO), alignment=TA_CENTER)),
        ]

    if kpis:
        ancho = min(2.9 * cm, 16.4 * cm / len(kpis))
        kpi_data = [[kpi_cell(k["valor_str"], k["label"], k["color"]) for k in kpis]]
        kpi_table = Table(kpi_data, colWidths=[ancho] * len(kpis))
        kpi_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("BOX", (0, 0), (-1, -1), 0.5, C(GRIS_BORDE)),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, C(GRIS_BORDE)),
            ("BACKGROUND", (0, 0), (-1, -1), C(GRIS_CLARO)),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ]))
        el.append(kpi_table)
        el.append(Spacer(1, 16))

    if tabla_headers and tabla_rows:
        el.append(Paragraph("DETALLE", st_seccion))
        el.append(HRFlowable(width="100%", thickness=0.4, color=C(GRIS_BORDE)))
        el.append(Spacer(1, 4))

        data = [tabla_headers] + [
            [Paragraph(str(c), st_celda) if isinstance(c, str) and len(c) > 14 else c for c in fila]
            for fila in tabla_rows
        ]
        t = Table(data, colWidths=tabla_col_widths)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), C(AZUL_CORP)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"),
            ("FONTSIZE", (0, 1), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, C(GRIS_CLARO)]),
            ("GRID", (0, 0), (-1, -1), 0.3, C(GRIS_BORDE)),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ]))
        el.append(t)
        el.append(Spacer(1, 16))
    elif tabla_headers:
        el.append(Paragraph("Sin datos para este período.", st_normal))
        el.append(Spacer(1, 16))

    if nota:
        el.append(HRFlowable(width="100%", thickness=0.4, color=C(GRIS_BORDE)))
        el.append(Spacer(1, 4))
        el.append(Paragraph(nota, st(fontName="Helvetica-Oblique", fontSize=8, textColor=C(GRIS_TEXTO))))
        el.append(Spacer(1, 8))

    el.append(HRFlowable(width="100%", thickness=0.5, color=C(AZUL_CORP)))
    el.append(Spacer(1, 4))
    el.append(Paragraph(
        f"CaseritoAI — Sistema de gestión para bodegas y tiendas | Reporte generado el {datetime.now(TZ_LIMA).strftime('%d/%m/%Y a las %H:%M')}",
        st(fontName="Helvetica", fontSize=7, textColor=C(GRIS_TEXTO))
    ))

    doc.build(el)
    return buffer.getvalue()


def _excel_dashboard(nombre_negocio: str, titulo: str, periodo_label: str,
                      kpis: list[dict], tabla_headers: list[str] | None,
                      tabla_rows: list[list] | None, col_moneda: set,
                      nombre_hoja: str, nota: str | None = None) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.page import PageMargins

    wb = openpyxl.Workbook()
    MONEDA = '"S/" #,##0.00'

    def fill(hex_color):
        return PatternFill("solid", fgColor=hex_color.replace("#", ""))

    def border():
        side = Side(style="thin", color="CBD5E1")
        return Border(left=side, right=side, top=side, bottom=side)

    ws = wb.active
    ws.title = nombre_hoja[:31]
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.5, right=0.5, top=0.6, bottom=0.6)

    n_cols = max(len(kpis), len(tabla_headers) if tabla_headers else 0, 3)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_cols)
    ws.cell(1, 1, nombre_negocio.upper()).font = Font(bold=True, size=16, color="1E3A5F", name="Calibri")
    ws.cell(1, 1).fill = fill("#F8FAFC")
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=n_cols)
    ws.cell(2, 1, f"{titulo} | {periodo_label}").font = Font(size=10, color="2563EB", name="Calibri")
    ws.cell(2, 1).fill = fill("#F8FAFC")

    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=n_cols)
    ws.cell(3, 1, f"Generado: {datetime.now(TZ_LIMA).strftime('%d/%m/%Y %H:%M')}").font = Font(size=9, color="94A3B8", name="Calibri")
    ws.cell(3, 1).fill = fill("#F8FAFC")
    for col in range(1, n_cols + 1):
        ws.cell(3, col).border = Border(bottom=Side(style="medium", color="1E3A5F"))
    ws.row_dimensions[4].height = 8

    fila_tabla = 5
    if kpis:
        ws.merge_cells(start_row=5, start_column=1, end_row=5, end_column=n_cols)
        ws.cell(5, 1, "INDICADORES DEL PERÍODO").font = Font(bold=True, size=11, color="FFFFFF", name="Calibri")
        ws.cell(5, 1).fill = fill("#1E3A5F")
        ws.cell(5, 1).alignment = Alignment(horizontal="center")
        ws.row_dimensions[5].height = 22

        for col, k in enumerate(kpis, 1):
            c1 = ws.cell(6, col, k["label"])
            c1.font = Font(size=8, color="475569", name="Calibri")
            c1.fill = fill("#F8FAFC")
            c1.alignment = Alignment(horizontal="center", wrap_text=True)
            c1.border = border()

            c2 = ws.cell(7, col, round(k["valor_num"], 2) if k["es_monto"] else k["valor_num"])
            c2.font = Font(bold=True, size=13, color=k["color"].replace("#", ""), name="Calibri")
            c2.fill = fill("#FFFFFF")
            c2.alignment = Alignment(horizontal="center")
            c2.border = border()
            if k["es_monto"]:
                c2.number_format = MONEDA
        ws.row_dimensions[7].height = 30
        fila_tabla = 9

    if tabla_headers and tabla_rows:
        ws.merge_cells(start_row=fila_tabla, start_column=1, end_row=fila_tabla, end_column=len(tabla_headers))
        ws.cell(fila_tabla, 1, "DETALLE").font = Font(bold=True, size=11, color="FFFFFF", name="Calibri")
        ws.cell(fila_tabla, 1).fill = fill("#1E3A5F")
        ws.cell(fila_tabla, 1).alignment = Alignment(horizontal="center")
        ws.row_dimensions[fila_tabla].height = 22

        fila_hdr = fila_tabla + 1
        for col, h in enumerate(tabla_headers, 1):
            cell = ws.cell(fila_hdr, col, h)
            cell.font = Font(bold=True, size=9, color="FFFFFF", name="Calibri")
            cell.fill = fill("#2563EB")
            cell.border = border()
            cell.alignment = Alignment(horizontal="center")

        for i, fila in enumerate(tabla_rows, 1):
            row = fila_hdr + i
            for col, val in enumerate(fila, 1):
                cell = ws.cell(row, col, val)
                cell.font = Font(size=9, name="Calibri", color="374151")
                cell.fill = fill("#F8FAFC" if i % 2 == 0 else "#FFFFFF")
                cell.border = border()
                if col in col_moneda:
                    cell.number_format = MONEDA
                    cell.alignment = Alignment(horizontal="right")
        ws.freeze_panes = ws.cell(fila_hdr + 1, 1).coordinate

        for col in range(1, len(tabla_headers) + 1):
            ws.column_dimensions[get_column_letter(col)].width = 24
        fila_fin = fila_hdr + len(tabla_rows)
    elif tabla_headers:
        ws.cell(fila_tabla + 1, 1, "Sin datos para este período.").font = Font(italic=True, size=9, color="94A3B8", name="Calibri")
        fila_fin = fila_tabla + 1
    else:
        fila_fin = fila_tabla

    if nota:
        fila_nota = fila_fin + 3
        ws.merge_cells(start_row=fila_nota, start_column=1, end_row=fila_nota + 1, end_column=n_cols)
        ws.cell(fila_nota, 1, nota).font = Font(italic=True, size=9, color="475569", name="Calibri")
        ws.cell(fila_nota, 1).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ── Entrypoints usados por el endpoint /reportes/dashboard/{tipo} ─────────

async def generar_reporte_resumen(negocio_id: UUID, periodo: str, db: AsyncSession, formato: str = "json"):
    s = await datos_resumen(negocio_id, periodo, db)
    if formato == "json":
        return s

    variacion_str = (f"{'+' if s['variacion_pct'] >= 0 else ''}{s['variacion_pct']}%") if s["variacion_pct"] is not None else "—"
    kpis = [
        {"label": "Venta total", "valor_str": f"S/{s['venta_total']:.2f}", "valor_num": s["venta_total"], "color": VERDE, "es_monto": True},
        {"label": "Transacciones", "valor_str": str(s["cantidad_transacciones"]), "valor_num": s["cantidad_transacciones"], "color": AZUL_MED, "es_monto": False},
        {"label": "Ticket promedio", "valor_str": f"S/{s['ticket_promedio']:.2f}", "valor_num": s["ticket_promedio"], "color": AZUL_MED, "es_monto": True},
        {"label": "Clientes atendidos", "valor_str": str(s["clientes_atendidos"]), "valor_num": s["clientes_atendidos"], "color": AZUL_MED, "es_monto": False},
        {"label": "Variación vs. período anterior", "valor_str": variacion_str, "valor_num": s["variacion_pct"] or 0,
         "color": VERDE if (s["variacion_pct"] or 0) >= 0 else ROJO, "es_monto": False},
    ]
    headers = ["Método de pago", "Monto", "% del total"]
    rows = [[m["metodo"], f"S/{m['monto']:.2f}", f"{m['pct']}%"] for m in s["metodos_pago"]]
    nota = None
    if s["producto_estrella"]:
        pe = s["producto_estrella"]
        nota = f"Producto estrella del período: {pe['nombre']} — {pe['unidades']:.0f} unidades vendidas, S/{pe['ingresos']:.2f} en ingresos."

    if formato == "pdf":
        return _pdf_dashboard(s["nombre_negocio"], "RESUMEN DIARIO DE VENTAS", s["periodo_label"], kpis, headers, rows, None, nota)
    return _excel_dashboard(s["nombre_negocio"], "RESUMEN DIARIO DE VENTAS", s["periodo_label"], kpis, headers, rows, {2}, "Resumen", nota)


async def generar_reporte_fiados(negocio_id: UUID, periodo: str, db: AsyncSession, formato: str = "json"):
    s = await datos_fiados(negocio_id, periodo, db)
    if formato == "json":
        return s

    kpis = [
        {"label": "Total por cobrar", "valor_str": f"S/{s['total_por_cobrar']:.2f}", "valor_num": s["total_por_cobrar"], "color": ROJO, "es_monto": True},
        {"label": "Clientes con deuda", "valor_str": str(s["num_deudores"]), "valor_num": s["num_deudores"], "color": AZUL_MED, "es_monto": False},
        {"label": "En riesgo (+30 días)", "valor_str": str(s["en_riesgo"]), "valor_num": s["en_riesgo"], "color": ROJO, "es_monto": False},
        {"label": "Cobrado en el período", "valor_str": f"S/{s['cobrado_periodo']:.2f}", "valor_num": s["cobrado_periodo"], "color": VERDE, "es_monto": True},
    ]
    headers = ["Cliente", "Celular", "Días de deuda", "Monto adeudado", "Riesgo"]
    rows = [
        [c["nombre"], c["celular"] or "—", str(c["dias_antiguedad"]), f"S/{c['monto']:.2f}", c["semaforo"].capitalize()]
        for c in s["clientes"]
    ]
    nota = "Semáforo de riesgo: Verde (menos de 15 días sin abonos), Amarillo (15 a 30 días), Rojo (más de 30 días)."

    if formato == "pdf":
        return _pdf_dashboard(s["nombre_negocio"], "CONTROL DE FIADOS (CUENTAS POR COBRAR)", s["periodo_label"], kpis, headers, rows, None, nota)
    return _excel_dashboard(s["nombre_negocio"], "CONTROL DE FIADOS (CUENTAS POR COBRAR)", s["periodo_label"], kpis, headers, rows, {4}, "Fiados", nota)


async def generar_reporte_inventario(negocio_id: UUID, periodo: str, db: AsyncSession, formato: str = "json"):
    s = await datos_inventario(negocio_id, periodo, db)
    if formato == "json":
        return s

    kpis = [
        {"label": "Valor total en stock", "valor_str": f"S/{s['valor_total_stock']:.2f}", "valor_num": s["valor_total_stock"], "color": VERDE, "es_monto": True},
        {"label": "Productos activos", "valor_str": str(s["total_productos"]), "valor_num": s["total_productos"], "color": AZUL_MED, "es_monto": False},
        {"label": "En stock crítico", "valor_str": str(s["productos_criticos"]), "valor_num": s["productos_criticos"], "color": ROJO, "es_monto": False},
    ]
    for clase in s["abc"]:
        kpis.append({
            "label": f"Clase {clase['clase']} — {clase['pct_productos']}% de productos",
            "valor_str": f"{clase['pct_venta']}% venta",
            "valor_num": clase["pct_venta"], "color": AZUL_MED, "es_monto": False,
        })

    headers = ["Producto", "Stock actual", "Stock mínimo", "Estado"]
    rows = [[a["nombre"], f"{a['stock']:.1f}", f"{a['minimo']:.1f}", a["estado"]] for a in s["alertas"]]
    nota = "Clasificación ABC sobre los ingresos del período seleccionado (Pareto: A hasta 80% acumulado, B hasta 95%, C el resto)."

    if formato == "pdf":
        return _pdf_dashboard(s["nombre_negocio"], "INVENTARIO Y VALORIZACIÓN", s["periodo_label"], kpis, headers, rows, None, nota)
    return _excel_dashboard(s["nombre_negocio"], "INVENTARIO Y VALORIZACIÓN", s["periodo_label"], kpis, headers, rows, set(), "Inventario", nota)


async def generar_reporte_resultados(negocio_id: UUID, periodo: str, db: AsyncSession, formato: str = "json"):
    s = await datos_resultados(negocio_id, periodo, db)
    if formato == "json":
        return s

    variacion_str = (f"{'+' if s['variacion_pct'] >= 0 else ''}{s['variacion_pct']}%") if s["variacion_pct"] is not None else "—"
    kpis = [
        {"label": "Ingresos por ventas", "valor_str": f"S/{s['ingresos']:.2f}", "valor_num": s["ingresos"], "color": VERDE, "es_monto": True},
        {"label": "Costo de ventas", "valor_str": f"S/{s['costo_ventas']:.2f}", "valor_num": s["costo_ventas"], "color": ROJO, "es_monto": True},
        {"label": "Utilidad bruta", "valor_str": f"S/{s['utilidad_bruta']:.2f}", "valor_num": s["utilidad_bruta"],
         "color": VERDE if s["utilidad_bruta"] >= 0 else ROJO, "es_monto": True},
        {"label": "Margen bruto", "valor_str": f"{s['margen_pct']}%" if s["margen_pct"] is not None else "—",
         "valor_num": s["margen_pct"] or 0, "color": AZUL_MED, "es_monto": False},
        {"label": "Variación vs. período anterior", "valor_str": variacion_str, "valor_num": s["variacion_pct"] or 0,
         "color": VERDE if (s["variacion_pct"] or 0) >= 0 else ROJO, "es_monto": False},
    ]
    headers = ["Mes", "Utilidad bruta"]
    rows = [[t["mes"], f"S/{t['utilidad']:.2f}"] for t in s["tendencia_6meses"]]
    nota = (
        f"Cobros de fiado en el período: S/{s['cobros_fiado']:.2f} (línea de caja aparte, no forma parte del margen "
        "porque no tiene un costo de venta asociado en la misma operación). Costo de ventas calculado solo sobre "
        "ventas al contado."
    )

    if formato == "pdf":
        return _pdf_dashboard(s["nombre_negocio"], "CONTABILIDAD Y RESULTADOS (P&L)", s["periodo_label"], kpis, headers, rows, None, nota)
    return _excel_dashboard(s["nombre_negocio"], "CONTABILIDAD Y RESULTADOS (P&L)", s["periodo_label"], kpis, headers, rows, {2}, "Resultados", nota)


GENERADORES_DASHBOARD = {
    "resumen": generar_reporte_resumen,
    "fiados": generar_reporte_fiados,
    "inventario": generar_reporte_inventario,
    "resultados": generar_reporte_resultados,
}
