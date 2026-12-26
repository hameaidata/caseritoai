"""
Carga masiva de productos por Excel — plantilla descargable + importación.

Diseño: la plantilla trae las columnas en un orden FIJO (ver ENCABEZADOS) y
la importación lee por POSICIÓN de columna, no por nombre de encabezado —
así no hay que adivinar variantes de texto ("Precio" vs "precio_venta" vs
"Precio de venta"). El único requisito real es "descarga la plantilla,
llénala, súbela tal cual" — si el negocio reordena o borra columnas, el
resultado es impredecible, así que la plantilla lo dice explícitamente en
la hoja de instrucciones.

Campos cubiertos: TODOS los que existen en el modelo Producto (ver
app/models/inventario.py) — incluyendo los que hacen falta para poder
vender el producto (precio_venta, unidad_venta) aunque el producto no
tenga SKU/código de barras (columna "Código" queda vacía y así se guarda:
Producto.codigo es nullable=True).
"""
import io
from datetime import date, datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inventario import (
    Categoria, Producto, MovimientoKardex, TipoKardex, UnidadMedida, AfectacionIGV,
)

AZUL_CORP = "1E3A5F"
AZUL_MED = "2563EB"
GRIS_CLARO = "F8FAFC"

# Orden fijo de columnas — la importación depende de este orden exacto.
ENCABEZADOS = [
    "Código (SKU, opcional)",
    "Nombre (obligatorio)",
    "Descripción",
    "Categoría",
    "Unidad de venta",
    "Unidad de compra",
    "Factor de conversión",
    "Precio de venta",
    "Costo promedio",
    "Stock actual",
    "Stock mínimo",
    "Fecha de vencimiento (AAAA-MM-DD)",
    "Días de alerta antes de vencer",
    "Afectación IGV",
]

FILAS_EJEMPLO = [
    ["ARR-001", "Arroz Costeño 5kg", "Bolsa de arroz extra", "Abarrotes", "UND", "CJA", 20, 18.50, 14.00, 40, 10, "", 30, "GRAVADO"],
    ["", "Plátano de seda (venta suelta)", "Sin código de barras", "Frutas y verduras", "KG", "KG", 1, 3.50, 2.00, 25, 5, "", 30, "GRAVADO"],
]

_UNIDADES_VALIDAS = [u.value for u in UnidadMedida]
_IGV_VALIDAS = {
    "10": AfectacionIGV.GRAVADO, "GRAVADO": AfectacionIGV.GRAVADO,
    "20": AfectacionIGV.EXONERADO, "EXONERADO": AfectacionIGV.EXONERADO,
    "30": AfectacionIGV.INAFECTO, "INAFECTO": AfectacionIGV.INAFECTO,
}


def generar_plantilla_excel() -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Productos"

    def fill(hex_color):
        return PatternFill("solid", fgColor=hex_color)

    def border():
        side = Side(style="thin", color="CBD5E1")
        return Border(left=side, right=side, top=side, bottom=side)

    for col, encabezado in enumerate(ENCABEZADOS, 1):
        cell = ws.cell(row=1, column=col, value=encabezado)
        cell.font = Font(bold=True, color="FFFFFF", size=10, name="Calibri")
        cell.fill = fill(AZUL_CORP)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border()
    ws.row_dimensions[1].height = 36

    for row_idx, fila in enumerate(FILAS_EJEMPLO, 2):
        for col_idx, valor in enumerate(fila, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=valor)
            cell.fill = fill(GRIS_CLARO)
            cell.border = border()
            cell.font = Font(italic=True, color="64748B", size=9, name="Calibri")

    anchos = [16, 28, 30, 16, 12, 12, 14, 12, 12, 11, 11, 22, 14, 14]
    for col, ancho in enumerate(anchos, 1):
        from openpyxl.utils import get_column_letter
        ws.column_dimensions[get_column_letter(col)].width = ancho
    ws.freeze_panes = "A2"

    # ── Hoja de instrucciones ──────────────────────────────────────────────
    ws2 = wb.create_sheet("Instrucciones")
    ws2.column_dimensions["A"].width = 100
    instrucciones = [
        "CÓMO LLENAR ESTA PLANTILLA",
        "",
        "1. No cambies el orden de las columnas ni borres la fila de encabezado (fila 1) de la hoja 'Productos'.",
        "2. Borra las 2 filas de ejemplo (fila 2 y 3) antes de subir el archivo, o déjalas — se detectan y se pueden ignorar si repites el mismo nombre.",
        "3. 'Código (SKU, opcional)' puede quedar VACÍO — muchos productos (fruta suelta, productos a granel) no tienen código de barras. Solo 'Nombre' es obligatorio.",
        "4. 'Categoría' es el NOMBRE de la categoría (ej. 'Abarrotes', 'Bebidas'). Si no existe todavía en tu negocio, se crea automáticamente.",
        "5. 'Unidad de venta' / 'Unidad de compra' deben ser una de estas: " + ", ".join(_UNIDADES_VALIDAS) + ".",
        "6. 'Afectación IGV' debe ser uno de: GRAVADO (18% IGV), EXONERADO (0%), INAFECTO. Si lo dejas vacío, se asume GRAVADO.",
        "7. 'Precio de venta' es el precio con el que se vende — sin esto el producto no se puede vender bien desde la app.",
        "8. 'Fecha de vencimiento' es opcional, formato AAAA-MM-DD (ej. 2026-12-31). Déjala vacía si el producto no vence.",
        "9. Los campos numéricos (precio, costo, stock, factor) solo aceptan números — usa punto decimal, no coma (ej. 18.50, no 18,50).",
    ]
    for i, texto in enumerate(instrucciones, 1):
        cell = ws2.cell(row=i, column=1, value=texto)
        if i == 1:
            cell.font = Font(bold=True, size=13, color=AZUL_CORP, name="Calibri")
        else:
            cell.font = Font(size=10, color="334155", name="Calibri")
        cell.alignment = Alignment(wrap_text=True, vertical="top")

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


class FilaImportada:
    def __init__(self, numero_fila: int):
        self.numero_fila = numero_fila
        self.errores: list[str] = []

    def ok(self) -> bool:
        return not self.errores


def _leer_texto(valor) -> Optional[str]:
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto or None


def _leer_numero(valor, default: float = 0.0) -> Optional[float]:
    if valor is None or str(valor).strip() == "":
        return default
    try:
        return float(str(valor).replace(",", "."))
    except ValueError:
        return None  # marca error — el llamador decide el mensaje


def _leer_fecha(valor) -> tuple[Optional[date], Optional[str]]:
    """Devuelve (fecha, error). openpyxl a veces ya entrega un datetime/date
    si la celda tiene formato de fecha; si es texto, se intenta parsear."""
    if valor is None or str(valor).strip() == "":
        return None, None
    if isinstance(valor, datetime):
        return valor.date(), None
    if isinstance(valor, date):
        return valor, None
    try:
        return datetime.strptime(str(valor).strip(), "%Y-%m-%d").date(), None
    except ValueError:
        return None, f"fecha de vencimiento inválida ('{valor}'), usa formato AAAA-MM-DD"


def clave_codigo(codigo) -> Optional[str]:
    """[v2.2] Código comparable: Excel convierte "00001" en el número 1, así que
    "00001", "1" y 1.0 son el mismo código; sin espacios ni mayúsculas/minúsculas."""
    if codigo is None:
        return None
    if isinstance(codigo, float) and codigo.is_integer():
        codigo = int(codigo)
    c = str(codigo).strip().upper()
    if not c:
        return None
    return (c.lstrip("0") or "0") if c.isdigit() else c


def _codigo_texto(valor) -> Optional[str]:
    """El código como se guarda: 1.0 de Excel → "1" (no "1.0")."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return _leer_texto(valor)


async def importar_productos_excel(
    contenido: bytes, negocio_id: UUID, usuario_id: UUID, db: AsyncSession,
    vista_previa: bool = False, decisiones: Optional[dict] = None,
) -> dict:
    """[v2.2] Una fila cuyo código ya existe en el negocio NO crea otro producto: suma su
    stock al existente. Si el nombre es distinto, el administrador elige cuál conservar
    (`decisiones` = {clave_codigo: "actual" | "nuevo"}; por defecto se conserva el actual).
    Con `vista_previa` solo informa qué pasaría, sin guardar nada."""
    import openpyxl

    decisiones = {clave_codigo(k): v for k, v in (decisiones or {}).items()}
    try:
        wb = openpyxl.load_workbook(io.BytesIO(contenido), data_only=True)
    except Exception:
        return {"creados": 0, "actualizados": 0, "existentes": [], "nuevos": 0,
                "errores": ["El archivo no es un Excel (.xlsx) válido o está corrupto."]}

    ws = wb.worksheets[0]

    cache_categorias: dict[str, UUID] = {}
    result_cat = await db.execute(select(Categoria).where(Categoria.negocio_id == negocio_id))
    for cat in result_cat.scalars().all():
        cache_categorias[cat.nombre.strip().lower()] = cat.id

    # Productos activos del negocio por código (el más antiguo si hubiera repetidos)
    por_codigo: dict[str, Producto] = {}
    existentes_bd = (await db.execute(select(Producto).where(
        Producto.negocio_id == negocio_id, Producto.activo == True,  # noqa: E712
        Producto.codigo.is_not(None)).order_by(Producto.created_at))).scalars().all()
    for prod in existentes_bd:
        por_codigo.setdefault(clave_codigo(prod.codigo), prod)

    errores: list[str] = []
    filas: list[dict] = []

    for fila_excel in ws.iter_rows(min_row=2, values_only=False):
        valores = [c.value for c in fila_excel]
        numero_fila = fila_excel[0].row if fila_excel else None
        if all(v is None or str(v).strip() == "" for v in valores):
            continue  # fila totalmente vacía — se ignora sin generar error

        fila = FilaImportada(numero_fila)

        codigo = _codigo_texto(valores[0]) if len(valores) > 0 else None
        nombre = _leer_texto(valores[1]) if len(valores) > 1 else None
        descripcion = _leer_texto(valores[2]) if len(valores) > 2 else None
        categoria_nombre = _leer_texto(valores[3]) if len(valores) > 3 else None
        unidad_venta_raw = (_leer_texto(valores[4]) or "UND").upper() if len(valores) > 4 else "UND"
        unidad_compra_raw = (_leer_texto(valores[5]) or "UND").upper() if len(valores) > 5 else "UND"
        factor_conversion = _leer_numero(valores[6], 1.0) if len(valores) > 6 else 1.0
        precio_venta = _leer_numero(valores[7], 0.0) if len(valores) > 7 else 0.0
        costo_promedio = _leer_numero(valores[8], 0.0) if len(valores) > 8 else 0.0
        stock_actual = _leer_numero(valores[9], 0.0) if len(valores) > 9 else 0.0
        stock_minimo = _leer_numero(valores[10], 0.0) if len(valores) > 10 else 0.0
        fecha_vencimiento, err_fecha = _leer_fecha(valores[11]) if len(valores) > 11 else (None, None)
        dias_alerta = _leer_numero(valores[12], 30) if len(valores) > 12 else 30
        igv_raw = (_leer_texto(valores[13]) or "GRAVADO").upper() if len(valores) > 13 else "GRAVADO"

        if not nombre:
            fila.errores.append("falta el nombre del producto")
        if unidad_venta_raw not in _UNIDADES_VALIDAS:
            fila.errores.append(f"unidad de venta inválida ('{unidad_venta_raw}')")
        if unidad_compra_raw not in _UNIDADES_VALIDAS:
            fila.errores.append(f"unidad de compra inválida ('{unidad_compra_raw}')")
        if factor_conversion is None:
            fila.errores.append("factor de conversión no es un número válido")
        if precio_venta is None:
            fila.errores.append("precio de venta no es un número válido")
        if costo_promedio is None:
            fila.errores.append("costo promedio no es un número válido")
        if stock_actual is None:
            fila.errores.append("stock actual no es un número válido")
        elif stock_actual < 0:
            fila.errores.append("el stock no puede ser negativo")
        if stock_minimo is None:
            fila.errores.append("stock mínimo no es un número válido")
        if dias_alerta is None:
            fila.errores.append("días de alerta no es un número válido")
        if err_fecha:
            fila.errores.append(err_fecha)
        if igv_raw not in _IGV_VALIDAS:
            fila.errores.append(f"afectación IGV inválida ('{igv_raw}')")

        if not fila.ok():
            errores.append(f"Fila {numero_fila}: " + "; ".join(fila.errores))
            continue

        filas.append(dict(
            fila=numero_fila, codigo=codigo, clave=clave_codigo(codigo), nombre=nombre, descripcion=descripcion,
            categoria=categoria_nombre, unidad_venta=unidad_venta_raw, unidad_compra=unidad_compra_raw,
            factor=factor_conversion, precio=precio_venta, costo=costo_promedio, stock=stock_actual,
            minimo=stock_minimo, vence=fecha_vencimiento, dias_alerta=int(dias_alerta), igv=igv_raw))

    # Filas del mismo Excel con el mismo código se juntan (se suma su stock)
    agrupadas: list[dict] = []
    por_clave: dict[str, dict] = {}
    for f in filas:
        if f["clave"] and f["clave"] in por_clave:
            previa = por_clave[f["clave"]]
            previa["stock"] += f["stock"]
            previa["filas_extra"].append(f["fila"])
            continue
        f["filas_extra"] = []
        agrupadas.append(f)
        if f["clave"]:
            por_clave[f["clave"]] = f

    nuevos = [f for f in agrupadas if not (f["clave"] and f["clave"] in por_codigo)]
    existentes = [f for f in agrupadas if f["clave"] and f["clave"] in por_codigo]
    resumen_existentes = []
    for f in existentes:
        prod = por_codigo[f["clave"]]
        resumen_existentes.append({
            "codigo": prod.codigo, "producto_id": str(prod.id), "fila": f["fila"],
            "nombre_actual": prod.nombre, "nombre_excel": f["nombre"],
            "conflicto_nombre": prod.nombre.strip().lower() != f["nombre"].strip().lower(),
            "stock_actual": float(prod.stock_actual or 0), "stock_a_sumar": f["stock"],
            "stock_final": float(prod.stock_actual or 0) + f["stock"],
        })

    if vista_previa:
        return {"nuevos": len(nuevos), "existentes": resumen_existentes, "errores": errores,
                "creados": 0, "actualizados": 0}

    async def categoria_id(nombre_cat: Optional[str]):
        if not nombre_cat:
            return None
        clave = nombre_cat.strip().lower()
        if clave not in cache_categorias:
            nueva_cat = Categoria(negocio_id=negocio_id, nombre=nombre_cat.strip())
            db.add(nueva_cat)
            await db.flush()
            cache_categorias[clave] = nueva_cat.id
        return cache_categorias[clave]

    productos_a_crear: list[tuple[Producto, float, float]] = []
    for f in nuevos:
        producto = Producto(
            negocio_id=negocio_id,
            codigo=f["codigo"],
            nombre=f["nombre"],
            descripcion=f["descripcion"],
            categoria_id=await categoria_id(f["categoria"]),
            unidad_venta=UnidadMedida(f["unidad_venta"]),
            unidad_compra=UnidadMedida(f["unidad_compra"]),
            factor_conversion=f["factor"],
            precio_venta=f["precio"],
            costo_promedio=f["costo"],
            stock_actual=f["stock"],
            stock_minimo=f["minimo"],
            fecha_vencimiento=f["vence"],
            dias_alerta_vencimiento=f["dias_alerta"],
            afectacion_igv=_IGV_VALIDAS[f["igv"]],
        )
        db.add(producto)
        productos_a_crear.append((producto, f["stock"], f["costo"]))

    # Existentes: se suma el stock al producto que ya tiene ese código
    for f in existentes:
        prod = por_codigo[f["clave"]]
        if decisiones.get(f["clave"]) == "nuevo":
            prod.nombre = f["nombre"]
        anterior = float(prod.stock_actual or 0)
        sumar = float(f["stock"] or 0)
        if sumar > 0:
            if f["costo"] and f["costo"] > 0:      # costo promedio ponderado
                base = max(anterior, 0)
                prod.costo_promedio = round(
                    (base * float(prod.costo_promedio or 0) + sumar * f["costo"]) / (base + sumar), 4)
            prod.stock_actual = anterior + sumar
            db.add(MovimientoKardex(
                negocio_id=negocio_id, producto_id=prod.id, usuario_id=usuario_id,
                tipo=TipoKardex.AJUSTE_POSITIVO, cantidad=sumar,
                costo_unitario=f["costo"] or float(prod.costo_promedio or 0),
                saldo_resultante=anterior + sumar,
                descripcion="Carga por Excel (suma al stock del mismo código)", referencia_tipo="AJUSTE",
            ))
        if (not prod.precio_venta or float(prod.precio_venta) <= 0) and f["precio"] and f["precio"] > 0:
            prod.precio_venta = f["precio"]          # solo completa un precio que faltaba

    if productos_a_crear:
        await db.flush()  # asigna IDs a todos los productos antes del kardex
        for producto, stock_inicial, costo in productos_a_crear:
            if stock_inicial and stock_inicial > 0:
                db.add(MovimientoKardex(
                    negocio_id=negocio_id,
                    producto_id=producto.id,
                    usuario_id=usuario_id,
                    tipo=TipoKardex.AJUSTE_POSITIVO,
                    cantidad=stock_inicial,
                    costo_unitario=costo,
                    saldo_resultante=stock_inicial,
                    descripcion="Stock inicial (carga masiva por Excel)",
                    referencia_tipo="AJUSTE",
                ))
    if productos_a_crear or existentes:
        await db.commit()

    return {"creados": len(productos_a_crear), "actualizados": len(existentes),
            "existentes": resumen_existentes, "nuevos": len(nuevos), "errores": errores}
