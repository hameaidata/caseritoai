"""
[v2.1] Reportes contables — FORMATO (PDF A4 y Excel), según el diseño aprobado
("CaseritoAI — Reportes contables", lienzo de diseño).

[APRENDE] Reglas de presentación que el contador espera:
  • Cada hoja identifica al contribuyente (nombre, RUC, dirección), el período,
    la fecha de emisión y "Página X de Y".
  • Montos con 2 decimales, alineados a la derecha; negativos entre paréntesis;
    subtotales con línea simple y el resultado final con doble línea.
  • Un solo color de acento (azul marino) y tinta casi negra: se imprime bien
    en blanco y negro.
  • El Excel lleva FÓRMULAS en los totales (=SUMA) para que el contador pueda
    auditar y rehacer cuentas.
"""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.reportes_contables_datos import TRAMOS

ACENTO = colors.HexColor("#1F2A44")
TINTA = colors.HexColor("#1A1A1A")
GRIS = colors.HexColor("#4A4A4A")
REGLA = colors.HexColor("#C8C8C8")
FILA = colors.HexColor("#E4E4E4")
FONDO = colors.HexColor("#F3F3F3")
MX, MTOP, MBOT = 15 * mm, 30 * mm, 18 * mm
ANCHO = A4[0] - 2 * MX
PIE_IZQ = "Generado con CaseritoAI · Documento de gestión interna"
PIE_DER = "No reemplaza los libros electrónicos SUNAT"
MEDIOS = {"EFECTIVO": "Efectivo", "YAPE": "Yape", "PLIN": "Plin", "IZIPAY": "Tarjeta (Izipay)"}


def fmt(x, dec: int = 2) -> str:
    """18450.5 → '18,450.50'; negativos entre paréntesis (convención contable)."""
    if x is None:
        return "—"
    v = float(x)
    s = f"{abs(v):,.{dec}f}"
    return f"({s})" if v < 0 else s


def pct(x) -> str:
    return "—" if x is None else f"{x:.1f} %"


def variacion(a, b) -> str:
    if not b:
        return "—"
    v = (a - b) / abs(b) * 100
    return f"{'+' if v >= 0 else ''}{v:.1f} %"


# ── PDF: base común ─────────────────────────────────────────────────────────

S_H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=TINTA)
S_SUB = ParagraphStyle("sub", fontName="Helvetica", fontSize=9.5, leading=13, textColor=GRIS)
S_DER = ParagraphStyle("der", parent=S_SUB, fontSize=8.5, leading=11.5, alignment=TA_RIGHT)
S_H2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=ACENTO, spaceAfter=5)
S_TXT = ParagraphStyle("txt", fontName="Helvetica", fontSize=8.5, leading=12.5, textColor=GRIS)
S_CEL = ParagraphStyle("cel", fontName="Helvetica", fontSize=8.5, leading=10.5, textColor=TINTA)
S_CEL2 = ParagraphStyle("cel2", parent=S_CEL, textColor=GRIS, fontSize=8)
S_KPI = ParagraphStyle("kpi", fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=TINTA)


def plural(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def corto(texto: str, n: int = 34) -> str:
    """Texto en una línea (las celdas con Paragraph se desalinean del resto de la fila)."""
    texto = texto or ""
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def _numerado(cab: dict):
    """Canvas que dibuja encabezado y pie en cada hoja y sabe el total de páginas."""
    class Canvas(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._paginas = []

        def showPage(self):
            self._paginas.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._paginas)
            for estado in self._paginas:
                self.__dict__.update(estado)
                self._marco(total)
                super().showPage()
            super().save()

        def _marco(self, total):
            w, h = A4
            y = h - 15 * mm
            self.setFillColor(ACENTO)
            self.setFont("Helvetica-Bold", 8.5)
            self.drawString(MX, y, cab["nombre"].upper())
            self.setFillColor(GRIS)
            self.setFont("Helvetica", 8.5)
            linea2 = " · ".join(x for x in (f"RUC {cab['ruc']}" if cab["ruc"] else "RUC no registrado",
                                            cab["direccion"]) if x)
            self.drawString(MX, y - 12, linea2)
            self.drawRightString(w - MX, y, f"Emitido: {cab['emitido']}")
            self.drawRightString(w - MX, y - 12, f"Página {self._pageNumber} de {total}")
            self.setStrokeColor(ACENTO)
            self.setLineWidth(1.5)
            self.line(MX, y - 20, w - MX, y - 20)
            self.setStrokeColor(REGLA)
            self.setLineWidth(0.6)
            self.line(MX, 12 * mm, w - MX, 12 * mm)
            self.setFont("Helvetica", 8)
            self.setFillColor(GRIS)
            self.drawString(MX, 12 * mm - 11, PIE_IZQ)
            self.drawRightString(w - MX, 12 * mm - 11, PIE_DER)
    return Canvas


def _titulo(titulo: str, subtitulo: str, derecha: str) -> Table:
    t = Table([[[Paragraph(titulo, S_H1), Spacer(1, 2), Paragraph(subtitulo, S_SUB)],
                Paragraph(derecha, S_DER)]], colWidths=[ANCHO * 0.74, ANCHO * 0.26])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def _tabla(filas: list, anchos: list, *, num_desde: int, totales: tuple = (), doble: tuple = (),
           cabecera: bool = True, gris: tuple = (), fuente: float = 8.5, pad: float = 3.2) -> Table:
    """Tabla contable: cabecera con reglas negras, filas con línea tenue,
    números a la derecha desde la columna `num_desde`, `totales` en negrita con
    regla arriba y `doble` con doble línea debajo."""
    t = Table(filas, colWidths=anchos, repeatRows=1 if cabecera else 0)
    st = [("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), fuente),
          ("TEXTCOLOR", (0, 0), (-1, -1), TINTA), ("LEFTPADDING", (0, 0), (-1, -1), 0),
          ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), pad),
          ("BOTTOMPADDING", (0, 0), (-1, -1), pad), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("ALIGN", (num_desde, 0), (-1, -1), "RIGHT"), ("RIGHTPADDING", (-1, 0), (-1, -1), 0)]
    if cabecera:
        st += [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("LINEABOVE", (0, 0), (-1, 0), 0.8, TINTA),
               ("LINEBELOW", (0, 0), (-1, 0), 0.8, TINTA)]
        st += [("LINEBELOW", (0, 1), (-1, -1), 0.4, FILA)]
    for r in totales:
        st += [("FONTNAME", (0, r), (-1, r), "Helvetica-Bold"), ("LINEABOVE", (0, r), (-1, r), 0.8, TINTA),
               ("LINEBELOW", (0, r), (-1, r), 0, colors.white)]
    for r in doble:
        st += [("FONTNAME", (0, r), (-1, r), "Helvetica-Bold"), ("LINEABOVE", (0, r), (-1, r), 0.8, TINTA),
               ("LINEBELOW", (0, r), (-1, r), 0.6, TINTA, None, None, None, 2, 1.6)]
    for r in gris:
        st += [("TEXTCOLOR", (0, r), (-1, r), GRIS)]
    t.setStyle(TableStyle(st))
    return t


def _caja(titulo: str, lineas: list[tuple[str, str]], total: tuple[str, str] | None = None, ancho=None) -> Table:
    filas = [[Paragraph(titulo.upper(), S_H2), ""]] + [[a, b] for a, b in lineas]
    if total:
        filas.append(list(total))
    t = Table(filas, colWidths=[(ancho or ANCHO / 2) * 0.62, (ancho or ANCHO / 2) * 0.38])
    st = [("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
          ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("SPAN", (0, 0), (1, 0)),
          ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
          ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]
    if total:
        st += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("LINEABOVE", (0, -1), (-1, -1), 0.8, TINTA)]
    t.setStyle(TableStyle(st))
    return t


def _marco_cajas(izq: Table, der: Table) -> Table:
    t = Table([[izq, der]], colWidths=[ANCHO / 2, ANCHO / 2])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, TINTA), ("LINEAFTER", (0, 0), (0, 0), 0.6, REGLA),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return t


def _nota(titulo: str | None, texto: str) -> list:
    out = []
    if titulo:
        out.append(Paragraph(f"<font color='#1A1A1A'><b>{titulo}</b></font>", S_TXT))
    out.append(Paragraph(texto, S_TXT))
    return out


def _pdf(cab: dict, historia: list) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=MX, rightMargin=MX, topMargin=MTOP, bottomMargin=MBOT,
                            title="Reporte contable", author="CaseritoAI")
    doc.build(historia, canvasmaker=_numerado(cab))
    return buf.getvalue()


def _en_soles(cab: dict, extra: str = "") -> str:
    return "Expresado en soles (S/)" + (f"<br/>{extra}" if extra else "")


# ── 1. Estado de resultados ─────────────────────────────────────────────────

def pdf_resultados(cab: dict, per, d: dict) -> bytes:
    a, b = d["actual"], d["anterior"]
    ea, eb = d["etiqueta_actual"], d["etiqueta_anterior"]
    sub = f"Período: {per.rango_texto} · Comparado con {eb}" + (" · Mes en curso" if per.en_curso else "")
    filas = [["Concepto", ea, eb, "Variación"],
             ["Ventas al contado", fmt(a["contado"]), fmt(b["contado"]), variacion(a["contado"], b["contado"])],
             ["Ventas al crédito (fiado)", fmt(a["credito"]), fmt(b["credito"]), variacion(a["credito"], b["credito"])],
             ["Ventas totales", fmt(a["total"]), fmt(b["total"]), variacion(a["total"], b["total"])],
             ["(−) Costo de ventas", fmt(-a["costo"]), fmt(-b["costo"]), variacion(a["costo"], b["costo"])],
             ["Utilidad bruta", fmt(a["utilidad"]), fmt(b["utilidad"]), variacion(a["utilidad"], b["utilidad"])],
             ["Margen bruto", pct(a["margen"]), pct(b["margen"]),
              "—" if a["margen"] is None or b["margen"] is None else f"{a['margen'] - b['margen']:+.1f} pp"]]
    principal = _tabla(filas, [ANCHO - 290, 100, 100, 90], num_desde=1, totales=(3,), doble=(5,), gris=(6,),
                       fuente=9.5, pad=4.5)
    medios = [["Medio", "Importe", "%"]]
    tot_c = a["contado"] or 1
    for clave, nombre in MEDIOS.items():
        v = a["por_medio"].get(clave, 0.0)
        if v:
            medios.append([nombre, fmt(v), f"{v / tot_c * 100:.1f}"])
    medios.append(["Total contado", fmt(a["contado"]), "100.0" if a["contado"] else "—"])
    w = ANCHO / 2 - 12
    t_medios = _tabla(medios, [w - 120, 80, 40], num_desde=1, totales=(len(medios) - 1,))
    tend = [["Mes", "Ventas", "Utilidad", "Margen"]] + [
        [x["mes"], fmt(x["ventas"]), fmt(x["utilidad"]), "—" if x["margen"] is None else f"{x['margen']:.1f}"]
        for x in d["tendencia"]]
    t_tend = _tabla(tend, [w - 190, 75, 70, 45], num_desde=1, totales=(len(tend) - 1,))
    dos = Table([[[Paragraph("VENTAS AL CONTADO POR MEDIO DE PAGO", S_H2), t_medios],
                  [Paragraph("EVOLUCIÓN DE LOS ÚLTIMOS 6 MESES", S_H2), t_tend]]], colWidths=[ANCHO / 2, ANCHO / 2])
    dos.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("RIGHTPADDING", (0, 0), (0, 0), 12), ("LEFTPADDING", (1, 0), (1, 0), 12),
                             ("RIGHTPADDING", (1, 0), (1, 0), 0)]))
    info = [f"Cobranza de fiados en el período: S/ {fmt(d['cobranzas'])} (ingreso de caja; no es venta del mes).",
            f"Saldo de cuentas por cobrar al {per.corte.strftime('%d/%m/%Y')}: S/ {fmt(d['saldo_cxc'])} — ver reporte de cuentas por cobrar.",
            f"Ventas anuladas en el período: {plural(a['anuladas_n'], 'operación', 'operaciones')} por "
            f"S/ {fmt(a['anuladas_monto'])} (excluidas de este estado)."]
    if a["fiados_directos_n"]:
        info.append(f"Incluye {plural(a['fiados_directos_n'], 'fiado registrado', 'fiados registrados')} "
                    f"directamente en la ficha del cliente por S/ {fmt(a['fiados_directos'])}.")
    caja = Table([[[Paragraph("<font color='#1A1A1A'><b>Información complementaria</b></font>", S_TXT)]
                   + [Paragraph(x, S_TXT) for x in info]]], colWidths=[ANCHO])
    caja.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, REGLA), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    firmas = Table([["Elaborado por", "", "Revisado por (contador)"]], colWidths=[ANCHO * 0.45, ANCHO * 0.1, ANCHO * 0.45])
    firmas.setStyle(TableStyle([("LINEABOVE", (0, 0), (0, 0), 0.8, TINTA), ("LINEABOVE", (2, 0), (2, 0), 0.8, TINTA),
                                ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("TEXTCOLOR", (0, 0), (-1, -1), GRIS),
                                ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 5)]))
    historia = [_titulo("Estado de resultados", sub, _en_soles(cab, "Montos con IGV incluido")), Spacer(1, 12),
                principal, Spacer(1, 20), dos, Spacer(1, 20), caja, Spacer(1, 14),
                *_nota("Criterios", "Las ventas se reconocen en la fecha de la operación (hora de Perú). El costo de "
                       "ventas sale del kardex, al costo promedio ponderado de cada producto al momento de vender. "
                       "No incluye gastos operativos (alquiler, servicios, sueldos), por lo que la utilidad bruta no "
                       "es la utilidad neta del negocio."),
                Spacer(1, 48), KeepTogether([firmas])]
    return _pdf(cab, historia)


# ── 2. Registro de ventas ───────────────────────────────────────────────────

def pdf_registro_ventas(cab: dict, per, d: dict) -> bytes:
    igv = cab["desagrega_igv"]
    if igv:
        enc = ["Fecha", "N.° operación", "Cliente", "Condición", "Medio", "Base", "IGV", "Total"]
        anchos = [52, 66, ANCHO - 52 - 66 - 54 - 50 - 58 - 44 - 58, 54, 50, 58, 44, 58]
    else:
        enc = ["Fecha", "N.° operación", "Cliente", "Condición", "Medio", "Total"]
        anchos = [56, 74, ANCHO - 56 - 74 - 64 - 62 - 70, 64, 62, 70]
    filas, gris = [enc], []
    for f in d["filas"]:
        fila = [f["fecha"].strftime("%d/%m/%Y"), f["numero"], corto(f["cliente"], 30), f["condicion"], f["medio"]]
        fila += ([fmt(f["base"]), fmt(f["igv"])] if igv else []) + [fmt(f["total"])]
        if f["anulada"]:
            gris.append(len(filas))
        filas.append(fila)
    tot = ["Totales del período", "", "", "", ""] + ([fmt(d["base"]), fmt(d["igv"])] if igv else []) + [fmt(d["total"])]
    filas.append(tot)
    tabla = _tabla(filas, anchos, num_desde=5, doble=(len(filas) - 1,), gris=tuple(gris), fuente=8)
    izq = _caja("Resumen del período", [("Operaciones válidas", f"{d['validas']:,}"),
                                         ("Operaciones anuladas", f"{d['anuladas_n']} · S/ {fmt(d['anuladas_monto'])}"),
                                         ("Ventas al contado", fmt(d["contado"])),
                                         ("Ventas al crédito", fmt(d["credito"]))], ancho=ANCHO / 2 - 20)
    if igv:
        der = _caja("Totales tributarios", [("Base imponible", fmt(d["base"])), ("IGV (18 %)", fmt(d["igv"]))],
                    ("Importe total", fmt(d["total"])), ancho=ANCHO / 2 - 20)
    else:
        der = _caja("Totales", [("Régimen", cab["regimen_texto"]), ("IGV", "No aplica")],
                    ("Importe total", fmt(d["total"])), ancho=ANCHO / 2 - 20)
    sub = f"Período: {per.rango_texto} · Ordenado por fecha y número"
    historia = [_titulo("Registro de ventas", sub, _en_soles(cab, "IGV 18 % desagregado" if igv else cab["regimen_texto"])),
                Spacer(1, 10), tabla, Spacer(1, 16), KeepTogether([_marco_cajas(izq, der)]), Spacer(1, 10),
                *_nota(None, "Las ventas anuladas se listan con importe cero para conservar la correlación numérica. "
                       "«Público general» agrupa ventas sin cliente identificado. Cuando el precio incluye IGV, la base "
                       "se obtiene dividiendo entre 1.18 solo los productos gravados. Este registro no reemplaza el "
                       "Registro de Ventas electrónico (SIRE) de SUNAT.")]
    return _pdf(cab, historia)


# ── 3. Cuentas por cobrar ───────────────────────────────────────────────────

def pdf_cuentas_por_cobrar(cab: dict, per, d: dict) -> bytes:
    nombres = {"0-30": "0 a 30 días", "31-60": "31 a 60 días", "61-90": "61 a 90 días", "+90": "Más de 90 días"}
    celdas = []
    for t in TRAMOS:
        extra = " · revisar cobrabilidad" if t == "+90" and d["tramos"][t] else ""
        celdas.append([Paragraph(nombres[t], S_TXT),
                       Paragraph(fmt(d['tramos'][t]), S_KPI),
                       Paragraph(f"{d['porcentajes'][t]:.1f} %{extra}", S_TXT)])
    kpis = Table([celdas], colWidths=[ANCHO / 4] * 4)
    kpis.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, TINTA), ("LINEAFTER", (0, 0), (2, 0), 0.6, REGLA),
                              ("BACKGROUND", (3, 0), (3, 0), FONDO), ("LEFTPADDING", (0, 0), (-1, -1), 9),
                              ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                              ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    filas = [["Cliente", "Último pago", "0–30", "31–60", "61–90", "+90", "Saldo"]]
    for c in d["clientes"]:
        filas.append([corto(c["cliente"], 30), c["ultimo_pago"].strftime("%d/%m/%Y") if c["ultimo_pago"] else "—",
                      *[fmt(c[t]) if c[t] else "—" for t in TRAMOS], fmt(c["saldo"])])
    filas.append([f"Total ({plural(d['deudores'], 'cliente', 'clientes')})", "", *[fmt(d["tramos"][t]) for t in TRAMOS], fmt(d["total"])])
    tabla = _tabla(filas, [ANCHO - 64 - 4 * 62 - 70, 64, 62, 62, 62, 62, 70], num_desde=2, doble=(len(filas) - 1,))
    m = d["movimiento"]
    mov = _tabla([["Saldo inicial", fmt(m["inicial"])], ["(+) Ventas al crédito del período", fmt(m["fiados"])],
                  ["(−) Cobranzas del período", fmt(-m["cobranzas"])], ["Saldo final", fmt(m["final"])]],
                 [190, 80], num_desde=1, totales=(3,), cabecera=False)
    nota = ("La antigüedad se cuenta desde la fecha de cada fiado; los pagos se aplican primero a la deuda más "
            "antigua.")
    if d["vencidos_90_n"]:
        nota += (f" Los saldos de más de 90 días ({plural(d['vencidos_90_n'], 'cliente', 'clientes')}, S/ {fmt(d['tramos']['+90'])}) "
                 "deben evaluarse para una posible estimación de cobranza dudosa.")
    if d["saldo_a_favor"]:
        nota += f" Hay S/ {fmt(d['saldo_a_favor'])} pagados de más por clientes (saldo a su favor), no incluidos."
    sub = f"Saldos al {per.corte.strftime('%d/%m/%Y')} · Ventas al crédito (fiados) pendientes de cobro"
    historia = [_titulo("Cuentas por cobrar — antigüedad de saldos", sub, _en_soles(cab)), Spacer(1, 12), kpis,
                Spacer(1, 14), tabla, Spacer(1, 18),
                KeepTogether([Paragraph(f"MOVIMIENTO DE {per.nombre.upper()}", S_H2), mov]), Spacer(1, 12),
                *_nota(None, nota)]
    return _pdf(cab, historia)


# ── 4. Inventario valorizado ────────────────────────────────────────────────

def pdf_inventario(cab: dict, per, d: dict) -> bytes:
    c = d["conciliacion"]
    w = ANCHO / 2 - 12
    conc = _tabla([[f"Inventario inicial ({per.desde.strftime('%d/%m')})", fmt(c["inicial"])],
                   ["(+) Compras del mes", fmt(c["compras"])], ["(−) Costo de ventas", fmt(-c["costo_ventas"])],
                   ["(±) Mermas y ajustes (neto)", fmt(c["ajustes"])],
                   [f"Inventario final ({per.corte.strftime('%d/%m')})", fmt(c["final"])]],
                  [w - 85, 85], num_desde=1, doble=(4,), cabecera=False)
    cats = [["Categoría", "Ítems", "Valor", "%"]] + [[corto(x["categoria"], 22), str(x["items"]), fmt(x["valor"]),
                                                     f"{x['pct']:.1f}"] for x in d["categorias"]]
    cats.append(["Total", str(d["items"]), fmt(c["final"]), "100.0" if d["items"] else "—"])
    t_cats = _tabla(cats, [w - 150, 34, 80, 36], num_desde=1, totales=(len(cats) - 1,))
    dos = Table([[[Paragraph("CONCILIACIÓN DEL MES", S_H2), conc], [Paragraph("RESUMEN POR CATEGORÍA", S_H2), t_cats]]],
                colWidths=[ANCHO / 2, ANCHO / 2])
    dos.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("RIGHTPADDING", (0, 0), (0, 0), 12), ("LEFTPADDING", (1, 0), (1, 0), 12),
                             ("RIGHTPADDING", (1, 0), (1, 0), 0)]))
    det = [["Código", "Producto", "Unid.", "Stock", "Costo prom.", "Valor"]]
    for x in d["detalle"]:
        det.append([corto(x["codigo"], 10), corto(x["producto"], 44), x["unidad"], fmt(x["stock"], 3 if x["unidad"] in ("KG", "LT") else 0),
                    fmt(x["costo"], 4), fmt(x["valor"])])
    det.append([f"Total ({d['items']} productos)", "", "", "", "", fmt(c["final"])])
    t_det = _tabla(det, [56, ANCHO - 56 - 36 - 58 - 70 - 72, 36, 58, 70, 72], num_desde=3, totales=(len(det) - 1,))
    obs = (f"{plural(d['bajo_minimo'], 'producto está', 'productos están')} por debajo de su stock mínimo · "
           f"{plural(d['sin_movimiento_n'], 'producto', 'productos')} sin movimiento en 60 días "
           f"(S/ {fmt(d['sin_movimiento_valor'])}).")
    sub = f"Al {per.corte.strftime('%d/%m/%Y')} · Método: costo promedio ponderado"
    historia = [_titulo("Inventario valorizado", sub, _en_soles(cab, "Valores al costo, sin IGV")), Spacer(1, 12), dos,
                Spacer(1, 18), Paragraph("DETALLE POR PRODUCTO (MAYOR VALOR PRIMERO)", S_H2), t_det, Spacer(1, 12),
                *_nota("Observaciones", obs + " El inventario de fechas pasadas se reconstruye desde el kardex.")]
    return _pdf(cab, historia)


# ── 5. Registro de compras ──────────────────────────────────────────────────

def pdf_registro_compras(cab: dict, per, d: dict) -> bytes:
    filas = [["Fecha", "Comprobante", "Proveedor / RUC", "Base", "IGV", "Total"]]
    for f in d["filas"]:
        ruc = f["ruc"] or "Sin RUC · no da crédito fiscal"
        filas.append([f["fecha"].strftime("%d/%m/%Y"), Paragraph(f"{f['tipo']}<br/>{f['numero']}", S_CEL),
                      [Paragraph(f["proveedor"], S_CEL), Paragraph(ruc, S_CEL2)],
                      fmt(f["base"]), fmt(f["igv"]), fmt(f["total"])])
    filas.append(["Totales del período", "", "", fmt(d["base_total"]), fmt(d["igv"]), fmt(d["total"])])
    tabla = _tabla(filas, [56, 92, ANCHO - 56 - 92 - 68 - 56 - 70, 68, 56, 70], num_desde=3, doble=(len(filas) - 1,))
    izq = _caja("Resumen del período", [("Compras gravadas (base)", fmt(d["gravadas"])),
                                         ("Compras no gravadas / sin comprobante", fmt(d["no_gravadas"]))],
                ("Costo de compras", fmt(d["base_total"])), ancho=ANCHO / 2 - 20)
    der = _caja("IGV y proveedores", [("IGV con crédito fiscal (facturas con RUC)", fmt(d["credito_fiscal"])),
                                       ("Pagos a proveedores del mes", fmt(d["pagos_mes"])),
                                       ("Por pagar al cierre", fmt(d["por_pagar"]))],
                ("Importe total de compras", fmt(d["total"])), ancho=ANCHO / 2 - 20)
    dif = d["base_total"] - d["ingresado_kardex"]
    nota = ("Solo las facturas con RUC del proveedor sustentan crédito fiscal; las boletas y compras sin comprobante se "
            "registran al costo. ")
    nota += (f"Ingresado al inventario (kardex) en el mes: S/ {fmt(d['ingresado_kardex'])}"
             + (f" — diferencia de S/ {fmt(dif)} por compras registradas sin detalle de productos." if abs(dif) >= 0.01 else
                " — coincide con el costo de compras.")
             + " Este registro no reemplaza el Registro de Compras electrónico (SIRE) de SUNAT.")
    sub = f"Período: {per.rango_texto} · Compras a proveedores"
    historia = [_titulo("Registro de compras", sub, _en_soles(cab, "IGV 18 % desagregado")), Spacer(1, 10), tabla,
                Spacer(1, 16), KeepTogether([_marco_cajas(izq, der)]), Spacer(1, 10), *_nota(None, nota)]
    return _pdf(cab, historia)


# ── Excel: base común ───────────────────────────────────────────────────────

NUM = '#,##0.00;(#,##0.00);"-"'
NEGRO = Side(style="thin", color="1A1A1A")
TENUE = Side(style="hair", color="C8C8C8")
DOBLE = Side(style="double", color="1A1A1A")
F_ACENTO = Font(name="Calibri", bold=True, color="1F2A44", size=10)
F_TITULO = Font(name="Calibri", bold=True, size=15)
F_GRIS = Font(name="Calibri", color="4A4A4A", size=10)
F_BOLD = Font(name="Calibri", bold=True, size=10)
F_NORMAL = Font(name="Calibri", size=10)


def _hoja(wb: Workbook, nombre: str, cab: dict, titulo: str, subtitulo: str, anchos: list[int]):
    ws = wb.active if wb.active.title == "Sheet" else wb.create_sheet()
    ws.title = nombre[:31]
    for i, w in enumerate(anchos, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws["A1"] = cab["nombre"].upper()
    ws["A1"].font = F_ACENTO
    ws["A2"] = " · ".join(x for x in (f"RUC {cab['ruc']}" if cab["ruc"] else "RUC no registrado", cab["direccion"]) if x)
    ws["A2"].font = F_GRIS
    ws["A3"] = f"Emitido: {cab['emitido']} · Expresado en soles (S/)"
    ws["A3"].font = F_GRIS
    ws["A5"] = titulo
    ws["A5"].font = F_TITULO
    ws["A6"] = subtitulo
    ws["A6"].font = F_GRIS
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.oddFooter.left.text = PIE_IZQ
    ws.oddFooter.right.text = "Página &P de &N"
    return ws


def _encabezado(ws, fila: int, columnas: list[str], num_desde: int):
    for i, txt in enumerate(columnas, 1):
        c = ws.cell(row=fila, column=i, value=txt)
        c.font = F_BOLD
        c.border = Border(top=NEGRO, bottom=NEGRO)
        c.alignment = Alignment(horizontal="right" if i >= num_desde else "left", vertical="center")
    ws.freeze_panes = ws.cell(row=fila + 1, column=1)
    ws.print_title_rows = f"{fila}:{fila}"


def _fila(ws, fila: int, valores: list, num_desde: int, *, negrita=False, linea=False, doble=False, gris=False):
    for i, v in enumerate(valores, 1):
        c = ws.cell(row=fila, column=i, value=v)
        c.font = F_BOLD if negrita else (Font(name="Calibri", size=10, color="767676") if gris else F_NORMAL)
        if i >= num_desde and (isinstance(v, (int, float)) or (isinstance(v, str) and v.startswith("="))):
            c.number_format = NUM
            c.alignment = Alignment(horizontal="right")
        c.border = Border(top=NEGRO if (linea or doble) else None, bottom=DOBLE if doble else TENUE)


def _xlsx(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _suma(col: int, f1: int, f2: int) -> str:
    letra = get_column_letter(col)
    return f"=SUM({letra}{f1}:{letra}{f2})"


def xlsx_resultados(cab, per, d) -> bytes:
    wb = Workbook()
    a, b = d["actual"], d["anterior"]
    ws = _hoja(wb, "Estado de resultados", cab, "Estado de resultados",
               f"Período: {per.rango_texto} · Comparado con {d['etiqueta_anterior']} · Montos con IGV incluido",
               [36, 16, 16, 12])
    _encabezado(ws, 8, ["Concepto", d["etiqueta_actual"], d["etiqueta_anterior"], "Variación"], 2)
    _fila(ws, 9, ["Ventas al contado", a["contado"], b["contado"], "=IF(C9=0,\"—\",(B9-C9)/C9)"], 2)
    _fila(ws, 10, ["Ventas al crédito (fiado)", a["credito"], b["credito"], "=IF(C10=0,\"—\",(B10-C10)/C10)"], 2)
    _fila(ws, 11, ["Ventas totales", "=B9+B10", "=C9+C10", "=IF(C11=0,\"—\",(B11-C11)/C11)"], 2, negrita=True, linea=True)
    _fila(ws, 12, ["(−) Costo de ventas", -a["costo"], -b["costo"], "=IF(C12=0,\"—\",(B12-C12)/C12)"], 2)
    _fila(ws, 13, ["Utilidad bruta", "=B11+B12", "=C11+C12", "=IF(C13=0,\"—\",(B13-C13)/C13)"], 2, negrita=True, doble=True)
    _fila(ws, 14, ["Margen bruto", "=IF(B11=0,\"—\",B13/B11)", "=IF(C11=0,\"—\",C13/C11)", None], 2, gris=True)
    for r in range(9, 15):
        ws.cell(row=r, column=4).number_format = "+0.0%;-0.0%;0.0%"
    for col in (2, 3):
        ws.cell(row=14, column=col).number_format = "0.0%"
    fila = 17
    ws.cell(row=fila - 1, column=1, value="Ventas al contado por medio de pago").font = F_ACENTO
    _encabezado(ws, fila, ["Medio", "Importe", "%"], 2)
    ws.freeze_panes = "A9"
    r0 = fila + 1
    for clave, nombre in MEDIOS.items():
        v = a["por_medio"].get(clave, 0.0)
        if v:
            fila += 1
            _fila(ws, fila, [nombre, v, None], 2)
    fila += 1
    _fila(ws, fila, ["Total contado", _suma(2, r0, fila - 1), None], 2, negrita=True, linea=True)
    for r in range(r0, fila + 1):
        ws.cell(row=r, column=3, value=f"=IF($B${fila}=0,0,B{r}/$B${fila})").number_format = "0.0%"
    fila += 3
    ws.cell(row=fila - 1, column=1, value="Evolución de los últimos 6 meses").font = F_ACENTO
    _encabezado(ws, fila, ["Mes", "Ventas", "Utilidad", "Margen"], 2)
    ws.freeze_panes = "A9"
    for x in d["tendencia"]:
        fila += 1
        _fila(ws, fila, [x["mes"], x["ventas"], x["utilidad"], f"=IF(B{fila}=0,\"—\",C{fila}/B{fila})"], 2)
        ws.cell(row=fila, column=4).number_format = "0.0%"
    fila += 2
    ws.cell(row=fila, column=1, value=f"Cobranza de fiados del período: {fmt(d['cobranzas'])} · "
                                      f"Saldo por cobrar al cierre: {fmt(d['saldo_cxc'])} · "
                                      f"Anuladas: {a['anuladas_n']} por {fmt(a['anuladas_monto'])}").font = F_GRIS
    ws.cell(row=fila + 1, column=1, value="Costo de ventas según kardex (costo promedio). No incluye gastos operativos.").font = F_GRIS
    return _xlsx(wb)


def xlsx_registro_ventas(cab, per, d) -> bytes:
    wb = Workbook()
    igv = cab["desagrega_igv"]
    cols = ["Fecha", "N.° operación", "Cliente", "Condición", "Medio"] + (["Base", "IGV"] if igv else []) + ["Total"]
    ws = _hoja(wb, "Registro de ventas", cab, "Registro de ventas", f"Período: {per.rango_texto}",
               [12, 15, 30, 11, 11] + ([13, 11] if igv else []) + [13])
    _encabezado(ws, 8, cols, 6)
    r = 8
    for f in d["filas"]:
        r += 1
        _fila(ws, r, [f["fecha"].strftime("%d/%m/%Y"), f["numero"], f["cliente"], f["condicion"], f["medio"]]
              + ([f["base"], f["igv"]] if igv else []) + [f["total"]], 6, gris=f["anulada"])
    tot = ["Totales del período", None, None, None, None]
    tot += [_suma(c, 9, r) for c in range(6, len(cols) + 1)]
    _fila(ws, r + 1, tot, 6, negrita=True, doble=True)
    ws.cell(row=r + 3, column=1, value=f"Operaciones válidas: {d['validas']} · Anuladas: {d['anuladas_n']} "
                                       f"(listadas en cero) · Contado: {fmt(d['contado'])} · Crédito: {fmt(d['credito'])}").font = F_GRIS
    return _xlsx(wb)


def xlsx_cuentas_por_cobrar(cab, per, d) -> bytes:
    wb = Workbook()
    ws = _hoja(wb, "Cuentas por cobrar", cab, "Cuentas por cobrar — antigüedad de saldos",
               f"Saldos al {per.corte.strftime('%d/%m/%Y')}", [30, 13, 12, 12, 12, 12, 13])
    _encabezado(ws, 8, ["Cliente", "Último pago", "0–30", "31–60", "61–90", "+90", "Saldo"], 3)
    r = 8
    for c in d["clientes"]:
        r += 1
        _fila(ws, r, [c["cliente"], c["ultimo_pago"].strftime("%d/%m/%Y") if c["ultimo_pago"] else "—",
                      *[c[t] for t in TRAMOS], f"=SUM(C{r}:F{r})"], 3)
    _fila(ws, r + 1, [f"Total ({d['deudores']} clientes)", None, *[_suma(c, 9, r) for c in range(3, 8)]], 3,
          negrita=True, doble=True)
    m = d["movimiento"]
    b = r + 4
    ws.cell(row=b - 1, column=1, value=f"Movimiento de {per.nombre}").font = F_ACENTO
    _fila(ws, b, ["Saldo inicial", None, m["inicial"]], 3)
    _fila(ws, b + 1, ["(+) Ventas al crédito del período", None, m["fiados"]], 3)
    _fila(ws, b + 2, ["(−) Cobranzas del período", None, -m["cobranzas"]], 3)
    _fila(ws, b + 3, ["Saldo final", None, f"=SUM(C{b}:C{b + 2})"], 3, negrita=True, doble=True)
    return _xlsx(wb)


def xlsx_inventario(cab, per, d) -> bytes:
    wb = Workbook()
    ws = _hoja(wb, "Inventario valorizado", cab, "Inventario valorizado",
               f"Al {per.corte.strftime('%d/%m/%Y')} · Costo promedio ponderado · Valores sin IGV", [12, 34, 8, 11, 13, 14])
    c = d["conciliacion"]
    ws.cell(row=8, column=1, value="Conciliación del mes").font = F_ACENTO
    _fila(ws, 9, ["Inventario inicial", None, None, None, None, c["inicial"]], 6)
    _fila(ws, 10, ["(+) Compras del mes", None, None, None, None, c["compras"]], 6)
    _fila(ws, 11, ["(−) Costo de ventas", None, None, None, None, -c["costo_ventas"]], 6)
    _fila(ws, 12, ["(±) Mermas y ajustes (neto)", None, None, None, None, c["ajustes"]], 6)
    _fila(ws, 13, ["Inventario final", None, None, None, None, "=SUM(F9:F12)"], 6, negrita=True, doble=True)
    _encabezado(ws, 16, ["Código", "Producto", "Unid.", "Stock", "Costo prom.", "Valor"], 4)
    r = 16
    for x in d["detalle"]:
        r += 1
        _fila(ws, r, [x["codigo"], x["producto"], x["unidad"], x["stock"], x["costo"], x["valor"]], 4)
        ws.cell(row=r, column=4).number_format = "#,##0.000" if x["unidad"] in ("KG", "LT") else "#,##0"
        ws.cell(row=r, column=5).number_format = "#,##0.0000"
    _fila(ws, r + 1, [f"Total ({d['items']} productos)", None, None, None, None, _suma(6, 17, r)], 4, negrita=True, doble=True)
    ws2 = wb.create_sheet("Por categoría")
    for i, w in enumerate([28, 8, 14, 8], 1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    _encabezado(ws2, 1, ["Categoría", "Ítems", "Valor", "%"], 2)
    rr = 1
    for x in d["categorias"]:
        rr += 1
        _fila(ws2, rr, [x["categoria"], x["items"], x["valor"], x["pct"] / 100], 2)
        ws2.cell(row=rr, column=4).number_format = "0.0%"
    _fila(ws2, rr + 1, ["Total", _suma(2, 2, rr), _suma(3, 2, rr), None], 2, negrita=True, linea=True)
    return _xlsx(wb)


def xlsx_registro_compras(cab, per, d) -> bytes:
    wb = Workbook()
    ws = _hoja(wb, "Registro de compras", cab, "Registro de compras", f"Período: {per.rango_texto}",
               [12, 16, 16, 32, 14, 9, 13, 11, 13])
    _encabezado(ws, 8, ["Fecha", "Comprobante", "Número", "Proveedor", "RUC", "Crédito fiscal", "Base", "IGV", "Total"], 7)
    r = 8
    for f in d["filas"]:
        r += 1
        _fila(ws, r, [f["fecha"].strftime("%d/%m/%Y"), f["tipo"], f["numero"], f["proveedor"], f["ruc"] or "—",
                      "Sí" if f["credito_fiscal"] else "No", f["base"], f["igv"], f["total"]], 7)
    _fila(ws, r + 1, ["Totales del período", None, None, None, None, None, *[_suma(c, 9, r) for c in (7, 8, 9)]], 7,
          negrita=True, doble=True)
    ws.cell(row=r + 3, column=1, value=f"IGV con crédito fiscal: {fmt(d['credito_fiscal'])} · Pagos a proveedores del mes: "
                                       f"{fmt(d['pagos_mes'])} · Por pagar al cierre: {fmt(d['por_pagar'])} · "
                                       f"Ingresado al kardex: {fmt(d['ingresado_kardex'])}").font = F_GRIS
    return _xlsx(wb)
