"""
Servicio de interpretación de voz — optimizado para precisión y velocidad.

Estrategia:
  1. Audio base64 → BytesIO (sin disco)
  2. Whisper-1 con prompt de contexto bodega → transcripción precisa en español peruano
  3. GPT-4o extrae lista de items con montos (mayor precisión que 4o-mini)
  Total: ~2-3s con alta precisión

Clave OpenAI → ConfiguracionNegocio → ConfiguracionSistema → .env
"""
import base64
import io
import json
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from decimal import Decimal

import openai
from fastapi import HTTPException
from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

from app.core.config import settings

# Prompt para Whisper: le da contexto del dominio para que no confunda
# "siete" con "7" o "arroz" con nombres propios
WHISPER_PROMPT = (
    "Bodega peruana, fiados y ventas al crédito. "
    "Productos comunes: arroz, azúcar, aceite, leche, pan, fideo, lenteja, "
    "pollo, huevo, papa, cebolla, tomate, sal, café, jabón, detergente. "
    "Montos en soles: cinco, diez, veinte, cincuenta. "
    "El vendedor puede decir: 'le fié', 'me debe', 'le di', 'a cuenta', 'pago'."
)

SYSTEM_PROMPT = """Eres el asistente de una bodega/tienda en Perú. El dueño habla rápido y menciona varios productos o pagos en una sola grabación.

Tu tarea: extraer TODOS los productos/montos como una lista ordenada en JSON.

Formato de respuesta (EXACTO, sin texto adicional):
{
  "items": [
    {
      "descripcion": "descripción completa del producto con cantidad/unidad si se menciona",
      "monto": número_decimal_en_soles,
      "confianza": "alta" | "media" | "baja"
    }
  ]
}

REGLAS ESTRICTAS:
1. Cada producto o pago = un item separado
2. El monto es SIEMPRE el precio/valor en soles (no la cantidad de producto)
3. Si dice "arroz 2 kilos 5 soles" → descripcion: "Arroz 2 kg", monto: 5
4. Si dice "lentejas 1 kilo 4" → descripcion: "Lentejas 1 kg", monto: 4
5. Si dice "huevo 7 soles" → descripcion: "Huevo", monto: 7
6. Si dice "me pagó 20" → descripcion: "Pago", monto: 20
7. Si dice solo un número sin producto → descripcion: "", monto: ese_número, confianza: "media"
8. Si no se entiende el monto → monto: 0, confianza: "baja"
9. Siempre devuelve al menos 1 item
10. Capitaliza la primera letra de cada descripción
11. Si el contexto es "proveedor" y dice "compré" o "traje" → el monto es lo que se debe al proveedor

EJEMPLOS:
Entrada: "arroz 2 kilos 5 soles, lentejas 1 kilo 4, huevo 1 kilo 7 soles"
Salida: {"items": [{"descripcion": "Arroz 2 kg", "monto": 5, "confianza": "alta"}, {"descripcion": "Lentejas 1 kg", "monto": 4, "confianza": "alta"}, {"descripcion": "Huevo 1 kg", "monto": 7, "confianza": "alta"}]}

Entrada: "le fié aceite diez soles y azúcar cinco"
Salida: {"items": [{"descripcion": "Aceite", "monto": 10, "confianza": "alta"}, {"descripcion": "Azúcar", "monto": 5, "confianza": "alta"}]}

Entrada: "pagó veinte soles"
Salida: {"items": [{"descripcion": "Pago", "monto": 20, "confianza": "alta"}]}
"""


async def get_openai_api_key(negocio_id: UUID | None, db: AsyncSession | None) -> str:
    """
    Resuelve la clave OpenAI a usar, en orden de prioridad:
    1. ConfiguracionNegocio.openai_api_key (clave propia de la empresa)
    2. ConfiguracionSistema.openai_api_key (clave global del sistema)
    3. settings.OPENAI_API_KEY (.env, último recurso)

    Usada por todos los módulos de voz (clientes, proveedores, ventas) para
    garantizar que cada empresa use su propia clave configurada en su registro.
    """
    if db is not None and negocio_id is not None:
        from app.models.configuracion import ConfiguracionNegocio, ConfiguracionSistema

        res = await db.execute(
            select(ConfiguracionNegocio).where(ConfiguracionNegocio.negocio_id == negocio_id)
        )
        conf = res.scalar_one_or_none()
        if conf and conf.openai_api_key:
            return conf.openai_api_key

        res2 = await db.execute(select(ConfiguracionSistema).where(ConfiguracionSistema.id == 1))
        sistema = res2.scalar_one_or_none()
        if sistema and sistema.openai_api_key:
            return sistema.openai_api_key

    return settings.OPENAI_API_KEY


# [v2.2] Un cliente por clave y por event loop: reutiliza la conexión HTTPS con OpenAI
# entre pedidos (se ahorra el saludo TLS, ~0.3 s). Se separa por loop porque un
# cliente httpx no puede usarse desde otro event loop (pasa en las pruebas).
_CLIENTES: dict[tuple[str, int], AsyncOpenAI] = {}
MODELO_RESPALDO_TRANSCRIPCION = "whisper-1"


def get_openai_client(api_key: str) -> AsyncOpenAI:
    """Cliente AsyncOpenAI para la clave resuelta (negocio → sistema → .env), reutilizado
    (la conexión queda abierta entre ventas). Espera amplia porque compras lee facturas con
    imagen; la venta por voz usa su propia espera corta con `with_options`."""
    import asyncio
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        return AsyncOpenAI(api_key=api_key, timeout=180)
    clave = (api_key, loop_id)
    cliente = _CLIENTES.get(clave)
    if cliente is None:
        if len(_CLIENTES) > 20:          # loops viejos: no acumular clientes
            _CLIENTES.clear()
        cliente = _CLIENTES[clave] = AsyncOpenAI(api_key=api_key, timeout=180)
    return cliente


def error_voz_http(e: Exception, accion: str = "procesar la voz") -> Exception:
    """[v2.1] Traduce un error de OpenAI a un mensaje que el bodeguero entienda.

    [APRENDE] Antes todo salía como 500 "Error al procesar voz: <texto técnico
    en inglés>". OpenAI distingue los casos y conviene separarlos:
      - 429 insufficient_quota → la CUENTA no tiene saldo (lo arregla el dueño
        de CaseritoAI recargando en platform.openai.com → Billing)
      - 429 rate limit         → demasiadas solicitudes seguidas: reintentar
      - 401                    → la clave está mal o fue revocada
    El detalle técnico va al log (CloudWatch), no a la pantalla del cliente.
    """
    # [v2.1] Errores ya preparados para el usuario (minutos agotados, sin clave...) pasan tal cual.
    from app.services.planes_service import VozAgotada
    if isinstance(e, (HTTPException, VozAgotada)):
        return e
    logging.getLogger("voz").warning("OpenAI falló al %s: %s: %s", accion, type(e).__name__, str(e)[:300])
    if isinstance(e, openai.RateLimitError):
        if "insufficient_quota" in str(e):
            return HTTPException(503, "El servicio de voz no está disponible: la cuenta de OpenAI no tiene saldo. "
                                      "Avisa al administrador de CaseritoAI. Mientras tanto, registra a mano.")
        return HTTPException(429, "Hay muchas solicitudes de voz en este momento. Intenta de nuevo en unos segundos.")
    if isinstance(e, openai.AuthenticationError):
        return HTTPException(503, "El servicio de voz no está disponible: la clave de OpenAI no es válida. "
                                  "Avisa al administrador de CaseritoAI.")
    if isinstance(e, (openai.APITimeoutError, openai.APIConnectionError)):
        return HTTPException(504, "El servicio de voz tardó demasiado. Revisa tu conexión e intenta de nuevo.")
    return HTTPException(500, f"No se pudo {accion}. Intenta de nuevo o registra a mano.")


# ── [v2.1] Medición de consumo de IA ─────────────────────────────────────────
# [APRENDE] Cada uso de voz deja una fila en consumo_ia (segundos de audio,
# tokens, costo en USD con los precios de la tabla modelos_ia). Los minutos de
# voz del plan se descuentan de ahí. Los modelos se eligen en
# configuracion_sistema (modelo_transcripcion / modelo_interpretacion) para
# poder cambiarlos sin desplegar cuando OpenAI apague los actuales.

@dataclass
class ContextoIA:
    client: AsyncOpenAI
    modelo_transcripcion: str
    modelo_texto: str
    clave_propia: bool
    segundos_audio: float = 0.0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    transcribio: bool = False
    interpreto: bool = False
    extra: dict = field(default_factory=dict)


async def resolver_clave(negocio_id: UUID | None, db: AsyncSession | None) -> tuple[str, bool]:
    """(clave, es_propia_del_negocio). Propia = el negocio paga su consumo: no se le limita."""
    if db is not None and negocio_id is not None:
        from app.models.configuracion import ConfiguracionNegocio
        propia = (await db.execute(select(ConfiguracionNegocio.openai_api_key)
                                   .where(ConfiguracionNegocio.negocio_id == negocio_id))).scalar_one_or_none()
        if propia:
            return propia, True
    return await get_openai_api_key(negocio_id, db), False


def duracion_audio(audio_bytes: bytes) -> float:
    """Segundos de audio REALES (se mide en el servidor, no se confía en el celular)."""
    try:
        from mutagen import File as MutagenFile
        m = MutagenFile(io.BytesIO(audio_bytes))
        if m is not None and m.info and m.info.length:
            return float(m.info.length)
    except Exception:
        pass
    # Respaldo: la app graba AAC a 64 kbps (VOZ_PRESET) → 8000 bytes por segundo.
    return len(audio_bytes) / 8000.0


def _nombre_por_formato(b: bytes) -> str:
    """OpenAI deduce el formato por la extensión: se elige según los primeros bytes
    (la app Android graba m4a; la versión web, webm)."""
    if b[:4] == b"RIFF":
        return "voz.wav"
    if b[:4] == b"OggS":
        return "voz.ogg"
    if b[:4] == b"\x1aE\xdf\xa3":
        return "voz.webm"
    if b[:3] == b"ID3" or b[:2] == b"\xff\xfb":
        return "voz.mp3"
    return "voz.m4a"


async def transcribir_audio(client: AsyncOpenAI, audio_base64: str, modelo: str = "whisper-1",
                            ctx: "ContextoIA | None" = None, prompt: str | None = None) -> str:
    """Transcribe un audio en base64 (versión anterior de la app)."""
    return await transcribir_bytes(client, base64.b64decode(audio_base64), modelo, ctx, prompt)


async def _transcribir(client: AsyncOpenAI, audio_bytes: bytes, modelo: str, prompt: str):
    buf = io.BytesIO(audio_bytes)
    buf.name = _nombre_por_formato(audio_bytes)
    if modelo == "whisper-1" or modelo.startswith("gpt-4o"):
        return await client.audio.transcriptions.create(
            model=modelo,
            file=buf,
            language="es",                 # español forzado
            response_format="text",        # más rápido que json
            prompt=prompt,                 # contexto: tipo de negocio y sus productos
            temperature=0,                 # sin creatividad = más literal y preciso
        )
    # gpt-transcribe y sucesores: `languages` (lista) en vez de `language`.
    # Si el modelo rechaza el contexto (prompt), se reintenta solo con lo mínimo.
    try:
        return await client.audio.transcriptions.create(
            model=modelo, file=buf, prompt=prompt, extra_body={"languages": ["es"]})
    except openai.BadRequestError as e:
        if "model" in str(e).lower() and "prompt" not in str(e).lower():
            raise
        buf.seek(0)
        return await client.audio.transcriptions.create(model=modelo, file=buf)


async def transcribir_bytes(client: AsyncOpenAI, audio_bytes: bytes, modelo: str = "whisper-1",
                            ctx: "ContextoIA | None" = None, prompt: str | None = None) -> str:
    """
    Transcribe audio (m4a de la app; también wav/ogg/webm/mp3) a texto en español.
    [v2.2] `prompt`: nombres de los productos del negocio (mejora marcas y nombres).
    Si el modelo configurado no existe o no está disponible para la clave, se usa
    whisper-1 para que la venta por voz nunca se caiga por un cambio de modelo.
    """
    if not audio_bytes:
        return ""
    segundos = duracion_audio(audio_bytes)
    prompt = (prompt or WHISPER_PROMPT)[:900]
    usado = modelo
    try:
        transcript = await _transcribir(client, audio_bytes, modelo, prompt)
    except (openai.NotFoundError, openai.PermissionDeniedError, openai.BadRequestError) as e:
        if modelo == MODELO_RESPALDO_TRANSCRIPCION:
            raise
        logging.getLogger("voz").warning("Modelo de transcripción %s no disponible (%s); se usa %s",
                                         modelo, str(e)[:200], MODELO_RESPALDO_TRANSCRIPCION)
        usado = MODELO_RESPALDO_TRANSCRIPCION
        transcript = await _transcribir(client, audio_bytes, usado, prompt)

    texto = transcript if isinstance(transcript, str) else getattr(transcript, "text", "") or ""
    usage = getattr(transcript, "usage", None)
    if usage is not None and getattr(usage, "seconds", None):
        segundos = float(usage.seconds)  # lo que OpenAI dice que cobró
    if ctx is not None:
        ctx.segundos_audio += segundos
        ctx.transcribio = True
        ctx.modelo_transcripcion = usado   # el consumo se cobra con el modelo realmente usado
    return texto.strip()


async def completar_json(ctx: ContextoIA, messages: list[dict], max_tokens: int) -> str:
    """Llama al modelo de texto configurado pidiendo JSON y suma los tokens al consumo.
    Los modelos nuevos (gpt-5/6) no aceptan max_tokens ni temperature: se reintenta sin ellos."""
    try:
        r = await ctx.client.chat.completions.create(
            model=ctx.modelo_texto, messages=messages, temperature=0, max_tokens=max_tokens,
            response_format={"type": "json_object"})
    except openai.BadRequestError as e:
        if "max_tokens" not in str(e) and "temperature" not in str(e):
            raise
        r = await ctx.client.chat.completions.create(
            model=ctx.modelo_texto, messages=messages, max_completion_tokens=max_tokens,
            response_format={"type": "json_object"})
    if r.usage is not None:
        ctx.tokens_entrada += int(r.usage.prompt_tokens or 0)
        ctx.tokens_salida += int(r.usage.completion_tokens or 0)
    ctx.interpreto = True
    return r.choices[0].message.content or ""


# [v2.2] Precio de respaldo (USD) cuando el modelo no tiene precio en la tabla modelos_ia:
# antes el costo quedaba en 0 y el panel del superadmin no mostraba el gasto real.
USD_MINUTO_DEFECTO = Decimal("0.006")          # transcripción (whisper-1 / gpt-4o-transcribe)
USD_MINUTO_MINI = Decimal("0.003")             # gpt-4o-mini-transcribe
USD_ENTRADA_MILLON_DEFECTO = Decimal("0.15")   # gpt-4o-mini
USD_SALIDA_MILLON_DEFECTO = Decimal("0.60")


def costo_estimado(segundos: float, modelo_transcripcion: str | None, tokens_in: int, tokens_out: int,
                   usd_minuto=None, usd_in=None, usd_out=None) -> Decimal:
    total = Decimal("0")
    if segundos and modelo_transcripcion:
        tarifa = usd_minuto if usd_minuto is not None else (
            USD_MINUTO_MINI if "mini" in modelo_transcripcion.lower() else USD_MINUTO_DEFECTO)
        total += Decimal(str(segundos)) / 60 * Decimal(str(tarifa))
    total += Decimal(tokens_in or 0) / 1_000_000 * Decimal(str(usd_in if usd_in is not None else USD_ENTRADA_MILLON_DEFECTO))
    total += Decimal(tokens_out or 0) / 1_000_000 * Decimal(str(usd_out if usd_out is not None else USD_SALIDA_MILLON_DEFECTO))
    return total.quantize(Decimal("0.000001"))


async def _costo_usd(db: AsyncSession, ctx: ContextoIA) -> Decimal:
    from app.models.plan import ModeloIA
    filas = {m.modelo: m for m in (await db.execute(select(ModeloIA).where(
        ModeloIA.modelo.in_([ctx.modelo_transcripcion, ctx.modelo_texto])))).scalars().all()}
    t = filas.get(ctx.modelo_transcripcion)
    m = filas.get(ctx.modelo_texto)
    return costo_estimado(ctx.segundos_audio if ctx.transcribio else 0, ctx.modelo_transcripcion,
                          ctx.tokens_entrada, ctx.tokens_salida,
                          t.usd_por_minuto if t is not None else None,
                          m.usd_entrada_millon if m is not None else None,
                          m.usd_salida_millon if m is not None else None)


async def registrar_consumo(db: AsyncSession, usuario, funcion: str, ctx: ContextoIA, exito: bool,
                            plan_id=None) -> None:
    """Guarda el uso en consumo_ia (nunca se borra). Nunca rompe la respuesta al usuario."""
    if not (ctx.transcribio or ctx.interpreto):
        return
    from app.models.plan import ConsumoIA
    negocio_id, usuario_id = usuario.negocio_id, usuario.id
    try:
        db.add(ConsumoIA(
            negocio_id=negocio_id, usuario_id=usuario_id, plan_id=plan_id, funcion=funcion,
            modelo_transcripcion=ctx.modelo_transcripcion if ctx.transcribio else None,
            segundos_audio=Decimal(str(round(ctx.segundos_audio, 2))),
            modelo_texto=ctx.modelo_texto if ctx.interpreto else None,
            tokens_entrada=ctx.tokens_entrada, tokens_salida=ctx.tokens_salida,
            costo_usd=await _costo_usd(db, ctx), clave_propia=ctx.clave_propia, exito=exito,
        ))
        await db.commit()
    except Exception:
        logging.getLogger("voz").exception("No se pudo registrar el consumo de IA")


@asynccontextmanager
async def sesion_ia(db: AsyncSession, usuario, funcion: str):
    """Verifica que queden minutos de voz, entrega el cliente de OpenAI con los
    modelos configurados y, al terminar (bien o mal), registra el consumo."""
    from app.services import planes_service

    clave, propia = await resolver_clave(usuario.negocio_id, db)
    if not clave:
        raise HTTPException(400, "No hay clave OpenAI configurada. El administrador debe configurarla en el panel.")
    cupo = None
    if not propia:
        cupo = await planes_service.exigir_voz_disponible(db, usuario)
    cfg = await planes_service.config(db)
    ctx = ContextoIA(
        client=get_openai_client(clave),
        modelo_transcripcion=(cfg.modelo_transcripcion if cfg and cfg.modelo_transcripcion else "whisper-1"),
        modelo_texto=(cfg.modelo_interpretacion if cfg and cfg.modelo_interpretacion else "gpt-4o-mini"),
        clave_propia=propia,
    )
    exito = False
    try:
        yield ctx
        exito = True
    finally:
        await registrar_consumo(db, usuario, funcion, ctx, exito, plan_id=cupo.plan_id if cupo else None)


async def procesar_voz(
    audio_base64: str | None = None,
    texto: str | None = None,
    contexto: str = "cliente",
    negocio_id: UUID | None = None,
    db: AsyncSession | None = None,
    usuario=None,
) -> dict:
    """
    Entrada: audio base64 o texto ya transcrito.
    Salida: {"items": [...], "transcripcion": "..."}
    [v2.1] Con `usuario`: verifica los minutos del plan y registra el consumo.
    """
    async with sesion_ia(db, usuario, f"voz_{contexto}") as ctx:
        # ── Paso 1: Transcripción ──────────────────────────────────────────
        transcripcion = texto or ""
        if audio_base64 and not texto:
            transcripcion = await transcribir_audio(ctx.client, audio_base64, ctx.modelo_transcripcion, ctx)

        if not transcripcion:
            return {"items": [], "transcripcion": ""}

        # ── Paso 2: Extracción de items con el modelo configurado ──────────
        # [v2.1] Antes gpt-4o fijo (unas 16 veces más caro que gpt-4o-mini, que ya
        # usaba ventas). Ahora configuracion_sistema.modelo_interpretacion.
        content = await completar_json(ctx, [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Contexto: {contexto}.\nTranscripción: {transcripcion}"},
        ], max_tokens=600)

    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return {"items": [], "transcripcion": transcripcion, "error": "Respuesta inválida del modelo"}

    # Normalizar estructura
    if "items" not in data:
        item_raw = {
            "descripcion": data.get("descripcion", ""),
            "monto": data.get("monto", 0),
            "confianza": data.get("confianza", "baja"),
        }
        data = {"items": [item_raw]}

    # Sanitizar items: monto siempre float, confianza siempre válido
    items_limpios = []
    for item in data.get("items", []):
        monto = item.get("monto", 0)
        try:
            monto = float(monto)
        except (ValueError, TypeError):
            monto = 0.0
        confianza = item.get("confianza", "baja")
        if confianza not in ("alta", "media", "baja"):
            confianza = "media"
        items_limpios.append({
            "descripcion": str(item.get("descripcion", "") or "").strip(),
            "monto": monto,
            "confianza": confianza,
        })

    data["items"] = items_limpios
    data["transcripcion"] = transcripcion
    return data
