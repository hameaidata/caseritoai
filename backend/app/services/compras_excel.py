"""[v2.2] Compras desde Excel: plantilla por país y previsualización.

Tres hojas: Comprobantes (cabecera), Detalle (productos de cada comprobante) y
Pagos. Nada se guarda al subir: se devuelve la vista previa con los errores de
cada fila, y la app confirma con POST /compras/lote (que omite los
comprobantes ya registrados, así que subir el mismo Excel dos veces no duplica).
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from app.schemas.compras import (BorradorCompra, FilaError, LineaCompra, PagoBorrador, PrevisualizacionExcel,
                                 ProveedorRef)
from app.services import paises
from app.services.compras_service import completar_borrador, pais_negocio
from app.services.identidad_fiscal import etiqueta

MAX_FILAS = 2000

COMPROBANTES = ["{id} proveedor", "Proveedor (nombre)", "Tipo de comprobante", "Serie", "Número", "Fecha de emisión",
                "Moneda", "Tipo de cambio", "Condición", "Fecha de vencimiento", "Total", "Impuesto ({imp})",
                "Medio de pago", "Descripción"]
DETALLE = ["{id} proveedor", "Serie", "Número", "Código del proveedor", "Descripción", "Presentación", "Cantidad",
           "Unidades por presentación", "Precio unitario", "Subtotal"]
PAGOS = ["{id} proveedor", "Proveedor (nombre)", "Fecha del pago", "Monto", "Medio de pago", "N° de operación",
         "Serie (comprobante que paga)", "Número (comprobante que paga)", "Descripción"]

_EJEMPLOS = {
    "PE": {"ruc": "20115190165", "prov": "DISTRIBUIDORA ABARROTERA DEL SUR EIRL", "tipo": "Boleta de venta",
           "serie": "BO02", "num": "001929", "total": 154.60, "lineas": [
               ("132", "ACEITE PRIMOR FS 5LT 1BDN", "1 UND", 1, 1, 31.00),
               ("1842", "IDEAL CREMOSITA MZC LAC X 395 GR. PE", "1 CAJA", 24, 1, 2.875),
               ("1628", "CHOCOLATE TAB PASTA S/A SDC TRAD. 100 GR.", "3 UNDS", 3, 1, 3.20),
               ("245", "FIDEO DON VITORIO X 250GR.", "1 PAQUETE", 20, 1, 1.175),
               ("DA1745", "-", "1 UND", 1, 1, 7.00),
               ("426", "MILO ACTIGEN-E X 400 GR.", "1 UND", 1, 1, 14.50)]},
    "CL": {"ruc": "76.123.456-0", "prov": "Distribuidora Ejemplo SpA", "tipo": "Factura electrónica",
           "serie": "", "num": "45821", "total": 59500, "lineas": [
               ("A10", "Aceite 1L", "1 CAJA", 12, 1, 2500), ("B20", "Arroz 1kg", "1 SACO", 20, 1, 1250)]},
    "BO": {"ruc": "1020703023", "prov": "Distribuidora Ejemplo SRL", "tipo": "Factura",
           "serie": "", "num": "1532", "total": 410.00, "lineas": [
               ("P1", "Aceite Fino 900ml", "1 CAJA", 12, 1, 15.00), ("P2", "Azúcar 1kg", "1 BOLSA", 25, 1, 9.20)]},
    "CO": {"ruc": "800.197.268-4", "prov": "Distribuidora Ejemplo SAS", "tipo": "Factura electrónica",
           "serie": "FE", "num": "10234", "total": 238000, "lineas": [
               ("10", "Aceite 1L", "1 CAJA", 12, 1, 9500), ("11", "Arroz 500g", "1 PACA", 25, 1, 4960)]},
}


def _cab(columnas, pais):
    cfg = paises.config(pais)
    return [c.format(id=etiqueta(pais), imp=cfg.impuesto) for c in columnas]


def plantilla(pais: str) -> bytes:
    cfg = paises.config(pais)
    ej = _EJEMPLOS[cfg.codigo]
    wb = Workbook()
    titulo = Font(bold=True, color="FFFFFF")
    relleno = PatternFill("solid", fgColor="1E3A8A")

    def hoja(ws, columnas, filas):
        ws.append(_cab(columnas, pais))
        for c in ws[1]:
            c.font, c.fill, c.alignment = titulo, relleno, Alignment(wrap_text=True, vertical="center")
        for f in filas:
            ws.append(f)
        for i, _ in enumerate(columnas, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = 22
        ws.freeze_panes = "A2"

    hoy = date.today()
    ws = wb.active
    ws.title = "Comprobantes"
    hoja(ws, COMPROBANTES, [[ej["ruc"], ej["prov"], ej["tipo"], ej["serie"], ej["num"], hoy, cfg.moneda, None,
                             "Crédito", hoy + timedelta(days=15), ej["total"], None,
                             None, "Ejemplo: bórralo y escribe tus compras"]])
    tipos = ",".join(cfg.comprobantes[k] for k in cfg.comprobantes if k != "NOTA_CREDITO")
    for col, lista in (("C", tipos), ("I", "Contado,Crédito"), ("G", f"{cfg.moneda},USD"),
                       ("M", ",".join(m.title() for m in cfg.medios_pago))):
        if len(lista) < 250:
            dv = DataValidation(type="list", formula1=f'"{lista}"', allow_blank=True)
            ws.add_data_validation(dv)
            dv.add(f"{col}2:{col}{MAX_FILAS}")
    hoja(wb.create_sheet("Detalle"), DETALLE,
         [[ej["ruc"], ej["serie"], ej["num"], c, d, pr, q, f, pu, round(q * pu, 2)] for c, d, pr, q, f, pu in ej["lineas"]])
    wp = wb.create_sheet("Pagos")
    hoja(wp, PAGOS, [[ej["ruc"], ej["prov"], hoy, round(ej["total"] / 2, 2), cfg.medios_pago[0].title(), None,
                      ej["serie"], ej["num"], "Ejemplo de pago parcial"]])
    dv = DataValidation(type="list", formula1='"' + ",".join(m.title() for m in cfg.medios_pago) + '"', allow_blank=True)
    wp.add_data_validation(dv)
    dv.add(f"E2:E{MAX_FILAS}")

    wi = wb.create_sheet("Instrucciones")
    for linea in [
        f"Plantilla de compras de CaseritoAI · {paises._ID[cfg.codigo].nombre} · moneda {cfg.moneda}",
        "",
        "1. Comprobantes: una fila por boleta o factura de tu proveedor.",
        f"   - {etiqueta(pais)} del proveedor: si aún no está en la app, se crea con el nombre de la columna B.",
        "   - Tipo: " + ", ".join(v for k, v in cfg.comprobantes.items() if k != "NOTA_CREDITO") + ".",
        "   - Fechas en formato día/mes/año. Condición: Contado (ya pagado) o Crédito (queda como deuda).",
        "   - Si es crédito y no pones vencimiento, se usan los días de crédito del proveedor.",
        f"   - Total en la moneda del comprobante. Si es USD, indica el tipo de cambio a {cfg.moneda}.",
        "",
        "2. Detalle (opcional): los productos de cada comprobante, unidos por proveedor + serie + número.",
        "   - Cantidad: cuántas presentaciones llegaron. Unidades por presentación: cuántas unidades",
        "     de venta trae cada una (1 si la cantidad ya está en unidades). Precio unitario: por presentación.",
        "   - La app reconoce tus productos por el código del proveedor o por el nombre; lo que no",
        "     reconozca te lo mostrará para que elijas el producto antes de guardar.",
        "",
        "3. Pagos (opcional): pagos que ya hiciste. Si indicas serie y número se aplican a ese comprobante;",
        "   si no, a los más antiguos.",
        "",
        "Al subir el archivo verás una vista previa con los errores de cada fila. Nada se guarda hasta",
        "que confirmes, y los comprobantes ya registrados no se duplican.",
    ]:
        wi.append([linea])
    wi.column_dimensions["A"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── Lectura ──────────────────────────────────────────────────────────────────

def _n(t) -> str:
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in t if not unicodedata.combining(c))).strip()


# El orden importa: "Tipo de cambio" antes que "Tipo", "N° de operación" antes que "Número"…
_CLAVES = {
    "ruc": ("ruc", "rut", "nit"), "proveedor": ("proveedor", "razon social"),
    "tc": ("tipo de cambio",), "tipo": ("tipo",), "serie": ("serie",),
    "operacion": ("n de operacion", "numero de operacion", "nro de operacion", "operacion"),
    "numero": ("numero", "folio", "nro"), "vence": ("fecha de vencimiento", "vencimiento", "vence"),
    "emision": ("fecha de emision", "fecha emision", "emision"), "fecha": ("fecha",), "moneda": ("moneda",),
    "condicion": ("condicion",), "total": ("total",), "impuesto": ("impuesto", "igv", "iva"), "medio": ("medio",),
    "descripcion": ("descripcion",), "codigo": ("codigo",), "presentacion": ("presentacion",),
    "cantidad": ("cantidad",), "factor": ("unidades por",), "precio": ("precio",), "subtotal": ("subtotal",),
    "monto": ("monto",),
}


def _mapa(cabecera) -> dict[str, int]:
    """Columna de cada dato por su nombre (tolera mayúsculas, tildes y orden distinto)."""
    m: dict[str, int] = {}
    for i, c in enumerate(cabecera):
        n = _n(c)
        if not n:
            continue
        for clave, pistas in _CLAVES.items():
            if clave not in m and any(n == p or n.startswith(p + " ") or n.startswith(p) and clave != "numero"
                                      or (clave == "numero" and n.startswith(p)) for p in pistas):
                m[clave] = i
                break
    return m


def _txt(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


def _num(v, campo, decimales_coma: bool) -> float | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d,.\-]", "", str(v))
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if (decimales_coma or len(s.split(",")[-1]) != 3) else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        raise ValueError(f"{campo}: \"{v}\" no es un número") from None


def _fecha(v, campo) -> date | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"{campo}: \"{v}\" no es una fecha (usa día/mes/año)")


def _tipo(v, cfg) -> str:
    n = _n(v)
    if not n:
        return "BOLETA" if "BOLETA" in cfg.comprobantes else "FACTURA"
    for k, nombre in cfg.comprobantes.items():
        if n in (_n(k), _n(nombre)) or _n(nombre).startswith(n) or n.startswith(_n(k).split()[0]):
            return k
    raise ValueError(f"Tipo de comprobante \"{v}\" no válido")


def _condicion(v) -> str:
    n = _n(v)
    if not n or n.startswith("cont"):
        return "CONTADO"
    if n.startswith("cred"):
        return "CREDITO"
    raise ValueError(f"Condición \"{v}\": usa Contado o Crédito")


def _medio(v, cfg) -> str:
    n = _n(v).upper().replace(" ", "_")
    if not n:
        return "EFECTIVO"
    return n if n in cfg.medios_pago or n == "NOTA_CREDITO" else "OTRO"


def _filas(ws):
    filas = list(ws.iter_rows(values_only=True))
    if not filas:
        return {}, []
    return _mapa(filas[0]), [(i + 2, f) for i, f in enumerate(filas[1:MAX_FILAS + 1])
                             if any(_txt(x) for x in f)]


def _hoja(wb, *nombres):
    for ws in wb.worksheets:
        if _n(ws.title) in nombres:
            return ws
    return None


async def previsualizar(db, usuario, contenido: bytes) -> PrevisualizacionExcel:
    pais = await pais_negocio(db, usuario.negocio_id)
    cfg = paises.config(pais)
    coma = pais in ("CL", "CO", "BO")   # 1.234,56
    try:
        wb = load_workbook(io.BytesIO(contenido), data_only=True, read_only=True)
    except Exception:
        raise HTTPException(400, "No se pudo leer el archivo. Usa la plantilla de compras en formato .xlsx") from None
    hc = _hoja(wb, "comprobantes")
    if hc is None:
        raise HTTPException(400, "El Excel no tiene la hoja \"Comprobantes\". Descarga la plantilla de compras.")
    errores: list[FilaError] = []
    compras: dict[tuple, BorradorCompra] = {}
    orden: list[tuple] = []
    ejemplos: set[tuple] = set()

    def val(fila, m, clave):
        i = m.get(clave)
        return fila[i] if i is not None and i < len(fila) else None

    m, filas = _filas(hc)
    for nfila, f in filas:
        try:
            ruc, nombre = _txt(val(f, m, "ruc")), _txt(val(f, m, "proveedor"))
            if not (ruc or nombre):
                raise ValueError(f"Falta el {etiqueta(pais)} o el nombre del proveedor")
            serie, numero = _txt(val(f, m, "serie")), _txt(val(f, m, "numero"))
            if _n(val(f, m, "descripcion")).startswith("ejemplo"):   # fila de ejemplo de la plantilla
                ejemplos.add((_n(ruc), (serie or "").upper(), (numero or "").lstrip("0")))
                continue
            b = BorradorCompra(
                proveedor=ProveedorRef(ruc=ruc, nombre=nombre or ruc), tipo_comprobante=_tipo(val(f, m, "tipo"), cfg),
                serie=serie, numero=numero, fecha_emision=_fecha(val(f, m, "emision"), "Fecha de emisión") or date.today(),
                moneda=(_txt(val(f, m, "moneda")) or cfg.moneda).upper(), tipo_cambio=_num(val(f, m, "tc"), "Tipo de cambio", coma),
                condicion=_condicion(val(f, m, "condicion")), fecha_vencimiento=_fecha(val(f, m, "vence"), "Vencimiento"),
                total=_num(val(f, m, "total"), "Total", coma), impuesto=_num(val(f, m, "impuesto"), "Impuesto", coma),
                medio_pago=_medio(val(f, m, "medio"), cfg), descripcion=_txt(val(f, m, "descripcion")), origen="EXCEL")
            if b.moneda not in (cfg.moneda, "USD"):
                raise ValueError(f"Moneda \"{b.moneda}\": usa {cfg.moneda} o USD")
            if b.moneda == "USD" and not b.tipo_cambio:
                raise ValueError("Comprobante en USD sin tipo de cambio")
            clave = (_n(ruc or nombre), (serie or "").upper(), (numero or "").lstrip("0"))
            if clave in compras and numero:
                raise ValueError("Comprobante repetido en el archivo")
            if not numero:
                clave = clave + (nfila,)
            compras[clave] = b
            orden.append(clave)
        except ValueError as e:
            errores.append(FilaError(hoja="Comprobantes", fila=nfila, error=str(e)))

    hd = _hoja(wb, "detalle")
    if hd is not None:
        m, filas = _filas(hd)
        for nfila, f in filas:
            try:
                ruc = _txt(val(f, m, "ruc"))
                clave = (_n(ruc), (_txt(val(f, m, "serie")) or "").upper(), (_txt(val(f, m, "numero")) or "").lstrip("0"))
                if clave in ejemplos:
                    continue
                b = compras.get(clave) or next((compras[k] for k in orden if k[1:3] == clave[1:3] and clave[0] and
                                                _n(compras[k].proveedor.nombre) == clave[0]), None)
                if b is None:
                    raise ValueError("No hay un comprobante con ese proveedor, serie y número en la hoja Comprobantes")
                cant = _num(val(f, m, "cantidad"), "Cantidad", coma)
                precio = _num(val(f, m, "precio"), "Precio unitario", coma)
                sub = _num(val(f, m, "subtotal"), "Subtotal", coma)
                if not cant or cant <= 0:
                    raise ValueError("Cantidad debe ser mayor a 0")
                if precio is None:
                    if sub is None:
                        raise ValueError("Falta el precio unitario")
                    precio = sub / cant
                desc = _txt(val(f, m, "descripcion")) or _txt(val(f, m, "codigo")) or "-"
                b.lineas.append(LineaCompra(codigo_proveedor=_txt(val(f, m, "codigo")), descripcion=desc,
                                            presentacion=_txt(val(f, m, "presentacion")), cantidad=cant,
                                            factor=_num(val(f, m, "factor"), "Unidades por presentación", coma) or 1,
                                            costo_unitario=precio, subtotal=sub))
            except ValueError as e:
                errores.append(FilaError(hoja="Detalle", fila=nfila, error=str(e)))

    pagos: list[PagoBorrador] = []
    hp = _hoja(wb, "pagos")
    if hp is not None:
        m, filas = _filas(hp)
        for nfila, f in filas:
            try:
                if _n(val(f, m, "descripcion")).startswith("ejemplo"):
                    continue
                ruc, nombre = _txt(val(f, m, "ruc")), _txt(val(f, m, "proveedor"))
                monto = _num(val(f, m, "monto"), "Monto", coma)
                if not (ruc or nombre):
                    raise ValueError("Falta el proveedor")
                if not monto or monto <= 0:
                    raise ValueError("Monto debe ser mayor a 0")
                pagos.append(PagoBorrador(proveedor=ProveedorRef(ruc=ruc, nombre=nombre or ruc), monto=monto,
                                          fecha=_fecha(val(f, m, "fecha"), "Fecha del pago") or date.today(),
                                          medio_pago=_medio(val(f, m, "medio"), cfg),
                                          numero_operacion=_txt(val(f, m, "operacion")),
                                          serie=_txt(val(f, m, "serie")), numero=_txt(val(f, m, "numero")),
                                          descripcion=_txt(val(f, m, "descripcion"))))
            except ValueError as e:
                errores.append(FilaError(hoja="Pagos", fila=nfila, error=str(e)))

    lista = [await completar_borrador(db, usuario, compras[k]) for k in orden]
    for b in lista:
        if b.lineas and b.total:
            suma = round(sum(l.subtotal if l.subtotal is not None else l.cantidad * l.costo_unitario for l in b.lineas), 2)
            if abs(suma - b.total) > max(0.05, b.total * 0.01) and abs(suma * (1 + cfg.tasa) - b.total) > max(0.05, b.total * 0.01):
                b.avisos.append(f"El total ({b.total}) no coincide con la suma de los productos ({suma})")
    for p in pagos:
        from app.services.compras_service import buscar_proveedor
        prov = await buscar_proveedor(db, usuario.negocio_id, pais, p.proveedor.ruc, p.proveedor.nombre)
        if prov:
            p.proveedor_id = prov.id
    return PrevisualizacionExcel(compras=lista, pagos=pagos, errores=errores)
