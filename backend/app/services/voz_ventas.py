"""[v2.2] Voz de ventas: rápida, clara y barata.

1. Transcripción con los nombres de los productos del negocio en el contexto
   (los más vendidos al final, que es lo que el modelo más tiene en cuenta).
2. Intérprete por reglas: "dos inca kola y medio kilo de arroz" se entiende en el
   servidor sin una segunda llamada a la IA. La IA solo entra en los casos raros
   (precios dichos, correcciones, frases largas o productos que no se reconocen).
3. Emparejamiento en el servidor con apodos aprendidos ("gaseosa" → Inca Kola 500ml),
   código, nombre y palabras (medidas unidas: "500 ml" = "500ml"; "vitorio" ≈ "vittorio").
"""
from __future__ import annotations

import difflib
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select

from app.models.inventario import AliasProducto, Producto
from app.models.venta import DetalleVenta, EstadoVenta, Venta
from app.services.compras_service import _norm, _palabras

# ── 1. Contexto para la transcripción ────────────────────────────────────────

_CACHE_CONTEXTO: dict[UUID, tuple[float, str, dict]] = {}
CONTEXTO_SEGUNDOS = 300
VENTA_TIMEOUT_S = 20   # por llamada a OpenAI (transcripción y, si hace falta, interpretación)
MAX_PROMPT = 850


async def _populares(db, negocio_id) -> dict[UUID, float]:
    desde = datetime.now(timezone.utc) - timedelta(days=60)
    filas = (await db.execute(
        select(DetalleVenta.producto_id, func.sum(DetalleVenta.cantidad))
        .join(Venta, Venta.id == DetalleVenta.venta_id)
        .where(Venta.negocio_id == negocio_id, Venta.estado == EstadoVenta.ACTIVA, Venta.created_at >= desde,
               DetalleVenta.producto_id.is_not(None))
        .group_by(DetalleVenta.producto_id))).all()
    return {pid: float(c or 0) for pid, c in filas}


async def contexto(db, negocio_id) -> tuple[str, dict[UUID, float]]:
    """Texto de contexto para el modelo de transcripción y popularidad de cada producto
    (se guarda 5 minutos por negocio para no consultar en cada venta)."""
    ahora = time.monotonic()
    guardado = _CACHE_CONTEXTO.get(negocio_id)
    if guardado and ahora - guardado[0] < CONTEXTO_SEGUNDOS:
        return guardado[1], guardado[2]
    populares = await _populares(db, negocio_id)
    nombres = (await db.execute(select(Producto.id, Producto.nombre).where(
        Producto.negocio_id == negocio_id, Producto.activo == True)  # noqa: E712
        .order_by(Producto.nombre).limit(400))).all()
    # Menos vendidos primero y los más vendidos al final (el modelo pesa más lo último)
    ordenados = sorted(nombres, key=lambda x: populares.get(x[0], 0))
    intro = "Venta en una bodega. Se dicen cantidades y productos, por ejemplo: dos gaseosas, medio kilo de arroz. Productos: "
    lista = ", ".join(dict.fromkeys(n for _, n in ordenados))
    texto = intro + lista
    if len(texto) > MAX_PROMPT:
        texto = intro + lista[-(MAX_PROMPT - len(intro)):].split(", ", 1)[-1]
    _CACHE_CONTEXTO[negocio_id] = (ahora, texto, populares)
    if len(_CACHE_CONTEXTO) > 500:
        _CACHE_CONTEXTO.clear()
    return texto, populares


def olvidar_contexto(negocio_id) -> None:
    _CACHE_CONTEXTO.pop(negocio_id, None)


# ── 2. Intérprete por reglas ─────────────────────────────────────────────────

_NUMEROS = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
    "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16,
    "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veinticinco": 25, "treinta": 30,
    "cuarenta": 40, "cincuenta": 50, "cien": 100, "medio": 0.5, "media": 0.5, "cuarto": 0.25,
}
_UNIDADES = {"kilo": "kg", "kilos": "kg", "kg": "kg", "k": "kg", "gramo": "g", "gramos": "g", "gr": "g", "g": "g",
             "litro": "lt", "litros": "lt", "lt": "lt", "l": "lt", "ml": "ml", "mililitros": "ml",
             "unidad": "und", "unidades": "und",
             "sobre": "und", "sobres": "und", "paquete": "und", "paquetes": "und", "bolsa": "und", "bolsas": "und",
             "botella": "und", "botellas": "und", "lata": "und", "latas": "und", "caja": "und", "cajas": "und",
             "docena": "doc", "docenas": "doc"}
# Muletillas del vendedor: no son parte del nombre del producto
_RELLENO = {"deme", "dame", "damelo", "quiero", "quisiera", "vendeme", "vende", "ponme", "pon", "me", "da", "por",
            "favor", "porfa", "porfavor", "senora", "senor", "casera", "casero", "nomas", "tambien", "ademas",
            "mas", "y", "e", "de", "del", "la", "el", "los", "las", "unos", "unas", "para", "llevo", "lleva", "va",
            "agrega", "agregale", "anade", "sumale", "con", "a"}
_SEPARADORES = re.compile(r"\s*(?:,|;|\.|\by\b|\be\b|\bmas\b|\btambien\b|\bademas\b)\s*")
# Señales de que el pedido no es simple: precios, correcciones, quitar productos…
_RARO = re.compile(r"\b(sol|soles|precio|cuesta|vale|a\s+\d+\s*soles|vuelto|descuento|rebaja|quita|quitale|"
                   r"saca|sacale|cambia|cambiale|en\s+vez|no\s+no|mejor|menos|sin)\b")


@dataclass
class ItemVoz:
    nombre_buscado: str
    cantidad: float = 1.0
    unidad: str | None = None
    producto_id: UUID | None = None
    producto_nombre: str | None = None
    precio_venta: float | None = None
    confianza: str = "baja"            # alta | media | baja
    candidatos: list[dict] = field(default_factory=list)


_MEDIDA_PALABRA = re.compile(
    r"\b(" + "|".join(sorted((k for k in _NUMEROS if k not in ("cuarto", "medio", "media")), key=len, reverse=True)) + r")\s+"
    r"(kilos?|kg|k|gramos?|gr|g|litros?|lt|l|ml|mililitros?)\b")


def _cifras_en_medidas(t: str) -> str:
    """"arroz costeno cinco kilos" → "arroz costeno 5 kilos"; "un kilo" → "1 kilo"."""
    def cambio(m):
        n = _NUMEROS[m.group(1)]
        return f"{int(n) if float(n).is_integer() else n} {m.group(2)}"
    return _MEDIDA_PALABRA.sub(cambio, t)


def _cantidad(tok: str) -> float | None:
    if tok in _NUMEROS:
        return float(_NUMEROS[tok])
    if re.fullmatch(r"\d+(?:[.,]\d+)?", tok):
        return float(tok.replace(",", "."))
    return None


def interpretar_reglas(texto: str) -> list[ItemVoz] | None:
    """Devuelve los ítems si el pedido es simple; None si conviene que lo vea la IA."""
    # [v2.2] Cantidad negativa ("-20 inca kola", "menos 20"): no es un pedido simple
    if re.search(r"(^|[\s,;])-\s*\d", texto or ""):
        return None
    # Las comas separan productos: se respetan antes de normalizar (la normalización las quita)
    t = " y ".join(x for x in (_norm(parte) for parte in re.split(r"[,;\n]+", texto or "")) if x)
    if not t or _RARO.search(t):
        return None
    t = _cifras_en_medidas(t)
    t = re.sub(r"\bun par de\b", "2", t)
    t = re.sub(r"\bmedia docena\b", "6", t)
    t = re.sub(r"\buna docena\b|\bla docena\b", "12", t)
    t = re.sub(r"\b(\d+)\s*(kg|kilos?|gr|gramos?|lt|litros?|ml)\b", r"\1 \2", t)
    items: list[ItemVoz] = []
    for trozo in [x for x in _SEPARADORES.split(t) if x and x.strip()]:
        toks = trozo.split()
        actual: list[str] = []
        cant: float | None = None
        unidad: str | None = None
        tras_medida = False          # "arroz costeño de 1 kg inca kola": la medida cierra el producto

        def cerrar():
            nombre = [w for w in actual if w not in _RELLENO]
            if nombre:
                items.append(ItemVoz(nombre_buscado=" ".join(nombre), cantidad=cant if cant else 1.0, unidad=unidad))
            elif cant is not None:
                items.append(ItemVoz(nombre_buscado="", cantidad=cant))   # cantidad sin producto: raro

        i = 0
        while i < len(toks):
            tok = toks[i]
            n = _cantidad(tok)
            siguiente_unidad = i + 1 < len(toks) and toks[i + 1] in _UNIDADES
            # "500 ml", "1 kg" dentro del nombre ("aceite 1 litro") se queda en el nombre
            es_medida = n is not None and siguiente_unidad and actual and any(w not in _RELLENO for w in actual)
            if es_medida:
                actual += [tok, toks[i + 1]]
                tras_medida = True
                i += 2
                continue
            if n is not None:
                if any(w not in _RELLENO for w in actual):      # empieza otro producto: "dos panes tres huevos"
                    cerrar()
                    actual, unidad = [], None
                cant = n if cant is None or not actual else n
                tras_medida = False
                if siguiente_unidad:
                    unidad = _UNIDADES[toks[i + 1]]
                    if unidad == "doc":
                        cant, unidad = cant * 12, None
                    elif unidad == "g":                     # 200 gramos de jamón → 0.2 kg
                        cant, unidad = cant / 1000, "kg"
                    elif unidad == "ml":
                        cant, unidad = cant / 1000, "lt"
                    i += 1
            else:
                if tras_medida and tok not in _RELLENO:      # empieza otro producto sin número
                    cerrar()
                    actual, cant, unidad = [], None, None
                tras_medida = False
                actual.append(tok)
            i += 1
        cerrar()
    if not items or any(not it.nombre_buscado or len(it.nombre_buscado.split()) > 6 or it.cantidad <= 0
                        or it.cantidad > 500 for it in items):
        return None
    return items


# ── 3. Emparejar con el inventario ───────────────────────────────────────────

def _singular(w: str) -> str:
    if len(w) > 4 and w.endswith("es") and not w.endswith("ces"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s"):
        return w[:-1]
    return w


def _tokens(n: str) -> list[str]:
    """Palabras útiles en orden, con las medidas unidas ("1 litro" → "1l")."""
    return [w for w in _palabras_ordenadas(n)]


def _palabras_ordenadas(n: str) -> list[str]:
    from app.services.compras_service import _UNIDAD, _VACIAS
    n = _cifras_en_medidas(n)
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*(gr|grs|gramos|g|kg|kilo|kilos|lts?|litros?|l|ml|cc|oz)\b",
               lambda m: m.group(1).replace(",", ".") + _UNIDAD.get(m.group(2), m.group(2)), n)
    vistos, out = set(), []
    for w in t.split():
        if w in _VACIAS or not (len(w) > 2 or any(ch.isdigit() for ch in w)) or w in vistos:
            continue
        vistos.add(w)
        out.append(w)
    return out


def _variantes(w: str) -> set[str]:
    """leches → {leches, leche}; panes → {panes, pane, pan}."""
    v = {w}
    if len(w) > 3 and w.endswith("s"):
        v.add(w[:-1])
    if len(w) > 4 and w.endswith("es"):
        v.add(w[:-2])
    return v


def _palabras_producto(nombre: str) -> set[str]:
    """Palabras del producto con sus formas y las palabras unidas ("coca cola" → "cocacola")."""
    ws = [w for w in _norm(nombre).split()]
    utiles = _palabras(_norm(nombre))
    out: set[str] = set()
    for w in utiles:
        out |= _variantes(w)
    for a, b in zip(ws, ws[1:]):
        out.add(a + b)
    return out


_MEDIDA_TOKEN = re.compile(r"^(\d+(?:\.\d+)?)(kg|g|l|ml|oz)$")
_A_BASE = {"kg": ("g", 1000), "g": ("g", 1), "l": ("ml", 1000), "ml": ("ml", 1), "oz": ("oz", 1)}


def _medidas(palabras) -> set[tuple[str, float]]:
    """{"5kg", "500ml"} → {("g", 5000), ("ml", 500)}: 1kg = 1000g, 1l = 1000ml."""
    out = set()
    for w in palabras:
        m = _MEDIDA_TOKEN.match(w)
        if m:
            base, f = _A_BASE[m.group(2)]
            out.add((base, round(float(m.group(1)) * f, 3)))
    return out


def _parecido(a: str, b: str) -> bool:
    """"vitorio" ≈ "vittorio". Filtro barato antes de difflib (inventarios de miles de productos)."""
    if a[0] != b[0] or abs(len(a) - len(b)) > 2:
        return False
    m = difflib.SequenceMatcher(None, a, b)
    return m.real_quick_ratio() >= 0.84 and m.quick_ratio() >= 0.84 and m.ratio() >= 0.84


def _clave_alias(nombre: str) -> str:
    return " ".join(_singular(w) for w in _norm(nombre).split() if w not in _RELLENO)[:120]


@dataclass
class _Catalogo:
    productos: list[Producto]
    alias: dict[str, UUID]
    populares: dict[UUID, float]
    palabras: dict[UUID, set[str]] = field(default_factory=dict)


async def catalogo(db, negocio_id, populares: dict | None = None) -> _Catalogo:
    prods = (await db.execute(select(Producto).where(Producto.negocio_id == negocio_id,
                                                     Producto.activo == True))).scalars().all()  # noqa: E712
    alias = {a.alias: a.producto_id for a in (await db.execute(select(AliasProducto).where(
        AliasProducto.negocio_id == negocio_id))).scalars().all()}
    cat = _Catalogo(list(prods), alias, populares if populares is not None else await _populares(db, negocio_id))
    for p in prods:
        cat.palabras[p.id] = _palabras_producto(p.nombre)
    return cat


def emparejar(nombre: str, cat: _Catalogo) -> tuple[Producto | None, int, list[Producto]]:
    """(producto, puntaje 0-100, candidatos). Los productos bloqueados (sin precio) no se ofrecen."""
    vendibles = [p for p in cat.productos if not p.precio_pendiente]
    por_id = {p.id: p for p in vendibles}
    clave = _clave_alias(nombre)
    if not clave:
        return None, 0, []
    if clave in cat.alias and cat.alias[clave] in por_id:
        return por_id[cat.alias[clave]], 100, []
    n = _norm(nombre)
    for p in vendibles:
        if p.codigo and p.codigo.strip().lower() == n:
            return p, 100, []
        if _norm(p.nombre) == n:
            return p, 100, []
    q = _tokens(n)
    if not q:
        return None, 0, []
    medidas_q = _medidas(q)
    puntajes: list[tuple[float, Producto]] = []
    for p in vendibles:
        pw = cat.palabras.get(p.id, set())
        if not pw:
            continue
        hallados = {i for i, w in enumerate(q) if (_variantes(w) & pw) or (len(w) > 4 and any(
            _parecido(w, x) for x in pw))}
        # "coca cola" dicho separado y el producto escrito junto ("Cocacola"), o al revés
        for i in range(len(q) - 1):
            if q[i] + q[i + 1] in pw:
                hallados |= {i, i + 1}
        iguales = len(hallados)
        if not iguales:
            continue
        base_producto = max(1, len(_palabras(_norm(p.nombre))))
        cubre = min(iguales / len(q), 1)          # cuánto de lo dicho está en el producto
        precision = min(iguales / base_producto, 1)   # cuánto del producto se dijo
        puntaje = 60 * cubre + 25 * precision + min(cat.populares.get(p.id, 0), 50) / 10
        if medidas_q:
            medidas_p = _medidas(pw)
            if medidas_p and not (medidas_q & medidas_p):
                puntaje -= 40      # dijo 5 kg y este es de 1 kg: otra presentación
        puntajes.append((puntaje, p))
    if not puntajes:
        return None, 0, []
    puntajes.sort(key=lambda x: -x[0])
    mejor, p = puntajes[0]
    if mejor >= 60:     # encontrado; si no es seguro, se ofrecen otras opciones
        return p, int(min(mejor, 99)), ([x[1] for x in puntajes[1:4]] if mejor < 85 else [])
    return None, int(mejor), [x[1] for x in puntajes[:3]]


_UNIDAD_GRANEL = {"KG": ("g", 1000), "G": ("g", 1), "LT": ("ml", 1000), "ML": ("ml", 1)}


def emparejar_con_granel(nombre: str, cantidad: float, cat: _Catalogo):
    """Si la medida dicha no es una presentación y el producto se vende por peso o volumen,
    la medida pasa a ser la cantidad: "arroz a granel 2 kilos" → 2 kg del arroz por kilo."""
    p, puntaje, cand = emparejar(nombre, cat)
    if p:
        return p, puntaje, cand, cantidad
    medidas = _medidas(_tokens(_norm(nombre)))
    if len(medidas) != 1 or cantidad != 1:
        return p, puntaje, cand, cantidad
    sin_medida = " ".join(w for w in _tokens(_norm(nombre)) if not _MEDIDA_TOKEN.match(w))
    p2, puntaje2, cand2 = emparejar(sin_medida, cat)
    unidad = getattr(getattr(p2, "unidad_venta", None), "value", getattr(p2, "unidad_venta", None))
    if p2 and str(unidad) in _UNIDAD_GRANEL:
        base, factor = _UNIDAD_GRANEL[str(unidad)]
        (b, valor), = medidas
        if b == base:
            return p2, puntaje2, cand2, round(valor / factor, 3)
    return p, puntaje, cand, cantidad


def resolver(items: list[ItemVoz], cat: _Catalogo) -> list[ItemVoz]:
    for it in items:
        p, puntaje, cand, it.cantidad = emparejar_con_granel(it.nombre_buscado, it.cantidad, cat)
        if p:
            it.producto_id, it.producto_nombre, it.precio_venta = p.id, p.nombre, float(p.precio_venta or 0)
        it.confianza = "alta" if puntaje >= 85 else "media" if puntaje >= 60 else "baja"
        it.candidatos = [{"producto_id": str(c.id), "nombre": c.nombre, "precio_venta": float(c.precio_venta or 0)}
                         for c in cand]
    return items


async def aprender(db, negocio_id, alias: str, producto_id: UUID) -> str | None:
    """Guarda "así llaman a este producto". Devuelve el apodo guardado (o None si no sirve)."""
    clave = _clave_alias(alias)
    if len(clave) < 2:
        return None
    p = (await db.execute(select(Producto).where(Producto.id == producto_id,
                                                 Producto.negocio_id == negocio_id))).scalar_one_or_none()
    if not p:
        return None
    a = (await db.execute(select(AliasProducto).where(AliasProducto.negocio_id == negocio_id,
                                                      AliasProducto.alias == clave))).scalar_one_or_none()
    if a:
        if a.producto_id == p.id:
            a.usos = (a.usos or 0) + 1
        else:
            a.producto_id, a.usos = p.id, 1
    else:
        db.add(AliasProducto(negocio_id=negocio_id, alias=clave, producto_id=p.id))
    await db.commit()
    return clave


# ── 4. IA solo para los casos raros ──────────────────────────────────────────

def instrucciones_ia(nombres_productos: list[str]) -> str:
    lista = "; ".join(nombres_productos[:80])
    return f"""Eres el asistente de caja de una bodega. Del dictado de una venta extrae los productos y cantidades.
Responde SOLO JSON: {{"items": [{{"nombre_buscado": str, "cantidad": number, "unidad": "und"|"kg"|"g"|"lt"|null}}]}}
Reglas: la cantidad se dice ANTES del producto; una medida después del nombre ("arroz costeño de 5 kilos",
"aceite de 1 litro") es la presentación y va en nombre_buscado ("arroz costeño 5kg"). Sin cantidad = 1;
"media"/"medio" = 0.5; "docena" = 12; "un par" = 2. Si el vendedor se corrige
("no, mejor tres"), usa lo último que dijo. Si quita un producto, no lo incluyas. Ignora precios y montos de dinero.
Si el producto dicho se parece a uno de esta lista, usa el nombre exacto de la lista en nombre_buscado: {lista}
Si no hay productos, devuelve {{"items": []}}."""


def items_desde_ia(contenido: str) -> list[ItemVoz]:
    try:
        datos = json.loads(contenido)
    except (json.JSONDecodeError, TypeError):
        return []
    out = []
    for i in datos.get("items", []) if isinstance(datos, dict) else []:
        try:
            nombre = str(i.get("nombre_buscado") or "").strip()
            cant = abs(float(i.get("cantidad") or 1))      # [v2.2] nunca negativa
        except (TypeError, ValueError, AttributeError):
            continue
        if nombre and 0 < cant <= 500:
            out.append(ItemVoz(nombre_buscado=nombre[:120], cantidad=cant, unidad=i.get("unidad")))
    return out


# ── 5. Flujo completo ────────────────────────────────────────────────────────

@dataclass
class ResultadoVoz:
    items: list[ItemVoz]
    texto: str
    fuente: str          # reglas | ia | vacio


def _encontrados(items: list[ItemVoz]) -> int:
    return sum(1 for i in items if i.producto_id)


async def procesar(db, usuario, audio: bytes | None, texto: str | None) -> ResultadoVoz:
    """Audio o texto → ítems emparejados con el inventario.
    Texto simple: sin IA (gratis e instantáneo). Audio: una sola llamada de transcripción
    y la IA de texto solo si las reglas no entienden el pedido o no encuentran productos."""
    from app.services.voz_service import completar_json, sesion_ia, transcribir_bytes

    negocio_id = usuario.negocio_id
    prompt, populares = await contexto(db, negocio_id)
    cat = await catalogo(db, negocio_id, populares)
    texto = (texto or "").strip()

    if texto and not audio:
        reglas = interpretar_reglas(texto)
        if reglas:
            resolver(reglas, cat)
            if _encontrados(reglas) == len(reglas):
                return ResultadoVoz(reglas, texto, "reglas")

    async with sesion_ia(db, usuario, "voz_venta") as ctx:
        # Venta: rápido o nada (la app espera 45 s). Comparte la conexión del cliente.
        if hasattr(ctx.client, "with_options"):
            ctx.client = ctx.client.with_options(timeout=VENTA_TIMEOUT_S, max_retries=1)
        if audio:
            texto = await transcribir_bytes(ctx.client, audio, ctx.modelo_transcripcion, ctx, prompt=prompt)
        if not texto:
            return ResultadoVoz([], "", "vacio")
        reglas = interpretar_reglas(texto)
        if reglas:
            resolver(reglas, cat)
            if _encontrados(reglas) == len(reglas):
                return ResultadoVoz(reglas, texto, "reglas")
        nombres = [p.nombre for p in sorted(cat.productos, key=lambda p: -cat.populares.get(p.id, 0))
                   if not p.precio_pendiente]
        contenido = await completar_json(ctx, [
            {"role": "system", "content": instrucciones_ia(nombres)},
            {"role": "user", "content": texto[:1000]}], max_tokens=400)
        ia = resolver(items_desde_ia(contenido), cat)
    # Si la IA no mejoró lo que entendieron las reglas, se quedan las reglas
    if reglas and _encontrados(reglas) >= _encontrados(ia):
        return ResultadoVoz(reglas, texto, "reglas")
    return ResultadoVoz(ia, texto, "ia")


# ── 6. Fiados por voz: el precio sale del inventario ────────────────────────

_NO_PRODUCTO = {"pago", "abono", "adelanto", "pago a cuenta", "deuda", "prestamo", "efectivo", "vuelto"}

INSTRUCCIONES_FIADO = """
ADEMÁS, en cada item agrega:
- "producto": el nombre del producto CON su presentación si se dice, sin la cantidad ni el precio
  (ej. "arroz costeño 5kg", "inca kola 500ml", "pan"). Vacío si es un pago.
- "cantidad": el número que se dice ANTES del producto ("dos arroz costeño de 5 kilos" = 2; sin número = 1;
  "medio" = 0.5; "docena" = 12). Una medida DESPUÉS del nombre ("de 5 kilos", "de 1 litro") es la
  presentación y va en "producto", no en "cantidad".
Si NO se dice el precio, pon monto: 0 (el sistema usa el precio de venta del inventario). NUNCA inventes un precio.
Si el producto se parece a uno de esta lista, usa ese nombre exacto en "producto": {lista}"""


def _item_fiado(nombre: str, cantidad: float, monto: float, confianza: str, cat: _Catalogo) -> dict:
    item = {"descripcion": nombre[:1].upper() + nombre[1:], "monto": round(max(monto, 0), 2),
            "confianza": confianza if confianza in ("alta", "media", "baja") else "media",
            "producto_id": None, "producto_nombre": None, "cantidad": cantidad or 1, "precio_unitario": None}
    if not nombre or _norm(nombre) in _NO_PRODUCTO:
        return item
    p, puntaje, _, cantidad = emparejar_con_granel(nombre, item["cantidad"], cat)
    if not p:
        return item
    item["cantidad"] = cantidad
    precio = float(p.precio_venta or 0)
    item.update(producto_id=str(p.id), producto_nombre=p.nombre, precio_unitario=precio, descripcion=p.nombre)
    if item["monto"] <= 0 and precio > 0:            # no dijo el precio: el del inventario
        item["monto"] = round(precio * item["cantidad"], 2)
        item["confianza"] = "alta" if puntaje >= 85 else "media"
    return item


async def procesar_fiado(db, usuario, audio: bytes | None, texto: str | None) -> dict:
    """Voz de fiados/pagos de clientes. "1 kilo de arroz" → Arroz 1kg con su precio de venta.
    Si se dice el precio ("arroz 5 soles"), se respeta lo dicho."""
    from app.services.voz_service import SYSTEM_PROMPT, completar_json, sesion_ia, transcribir_bytes

    negocio_id = usuario.negocio_id
    prompt, populares = await contexto(db, negocio_id)
    cat = await catalogo(db, negocio_id, populares)
    texto = (texto or "").strip()

    def por_reglas(t: str) -> list[dict] | None:
        reglas = interpretar_reglas(t)
        if not reglas:
            return None
        items = [_item_fiado(i.nombre_buscado, i.cantidad, 0, "alta", cat) for i in reglas]
        return items if all(i["producto_id"] and i["monto"] > 0 for i in items) else None

    if texto and not audio and (r := por_reglas(texto)):
        return {"items": r, "transcripcion": texto}

    async with sesion_ia(db, usuario, "voz_cliente") as ctx:
        if hasattr(ctx.client, "with_options"):
            ctx.client = ctx.client.with_options(timeout=VENTA_TIMEOUT_S, max_retries=1)
        if audio:
            texto = await transcribir_bytes(ctx.client, audio, ctx.modelo_transcripcion, ctx, prompt=prompt)
        if not texto:
            return {"items": [], "transcripcion": ""}
        if r := por_reglas(texto):
            return {"items": r, "transcripcion": texto}
        nombres = [p.nombre for p in sorted(cat.productos, key=lambda p: -cat.populares.get(p.id, 0))
                   if not p.precio_pendiente][:80]
        contenido = await completar_json(ctx, [
            {"role": "system", "content": SYSTEM_PROMPT + INSTRUCCIONES_FIADO.format(lista="; ".join(nombres))},
            {"role": "user", "content": f"Contexto: cliente.\nTranscripción: {texto[:1000]}"}], max_tokens=700)
    try:
        datos = json.loads(contenido)
    except (json.JSONDecodeError, TypeError):
        return {"items": [], "transcripcion": texto, "error": "Respuesta inválida del modelo"}
    crudos = datos.get("items") if isinstance(datos, dict) else None
    if crudos is None and isinstance(datos, dict):
        crudos = [datos]
    items = []
    for i in crudos or []:
        if not isinstance(i, dict):
            continue
        try:
            monto = float(i.get("monto") or 0)
            cantidad = float(i.get("cantidad") or 1)
        except (TypeError, ValueError):
            monto, cantidad = 0.0, 1.0
        verificar = not 0 < cantidad <= 500 or monto < 0
        if cantidad < 0:
            cantidad = abs(cantidad)                 # "-20" → 20, y la app lo marca para verificar
        if not 0 < cantidad <= 500:
            cantidad = 1.0
        nombre = str(i.get("producto") or "").strip() or str(i.get("descripcion") or "").strip()
        it = _item_fiado(nombre, cantidad, abs(monto), str(i.get("confianza") or "media"), cat)
        if verificar:
            it["confianza"] = "baja"
        if not it["producto_id"] and i.get("descripcion"):
            it["descripcion"] = str(i["descripcion"]).strip()   # se conserva lo que entendió la IA
        items.append(it)
    return {"items": items, "transcripcion": texto}
