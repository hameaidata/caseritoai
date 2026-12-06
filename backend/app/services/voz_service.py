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


def get_openai_client(api_key: str) -> AsyncOpenAI:
    """Crea un cliente AsyncOpenAI a partir de la clave resuelta (negocio → sistema → .env)."""
    return AsyncOpenAI(api_key=api_key)


def error_voz_http(e: Exception, accion: str = "procesar la voz") -> HTTPException:
    """[v2.1] Traduce un error de OpenAI a un mensaje que el bodeguero entienda.

    [APRENDE] Antes todo salía como 500 "Error al procesar voz: <texto técnico
    en inglés>". OpenAI distingue los casos y conviene separarlos:
      - 429 insufficient_quota → la CUENTA no tiene saldo (lo arregla el dueño
        de CaseritoAI recargando en platform.openai.com → Billing)
      - 429 rate limit         → demasiadas solicitudes seguidas: reintentar
      - 401                    → la clave está mal o fue revocada
    El detalle técnico va al log (CloudWatch), no a la pantalla del cliente.
    """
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


async def transcribir_audio(client: AsyncOpenAI, audio_base64: str) -> str:
    """
    Transcribe un audio en base64 (m4a) a texto en español usando Whisper.
    Reutilizable por cualquier módulo que capture voz (clientes, proveedores, ventas).
    """
    audio_bytes = base64.b64decode(audio_base64)
    buf = io.BytesIO(audio_bytes)
    buf.name = "voz.m4a"

    transcript = await client.audio.transcriptions.create(
        model="whisper-1",
        file=buf,
        language="es",                 # español forzado
        response_format="text",        # más rápido que json
        prompt=WHISPER_PROMPT,         # contexto bodega peruana
        temperature=0,                 # sin creatividad = más literal y preciso
    )
    return transcript.strip() if isinstance(transcript, str) else str(transcript)


async def procesar_voz(
    audio_base64: str | None = None,
    texto: str | None = None,
    contexto: str = "cliente",
    negocio_id: UUID | None = None,
    db: AsyncSession | None = None,
) -> dict:
    """
    Entrada: audio base64 o texto ya transcrito.
    Salida: {"items": [...], "transcripcion": "..."}
    """
    api_key = await get_openai_api_key(negocio_id, db)
    if not api_key:
        return {"items": [], "transcripcion": "", "error": "No hay clave de OpenAI configurada"}

    client = get_openai_client(api_key)

    # ── Paso 1: Transcripción con Whisper ──────────────────────────────────────
    transcripcion = texto or ""
    if audio_base64 and not texto:
        transcripcion = await transcribir_audio(client, audio_base64)

    if not transcripcion:
        return {"items": [], "transcripcion": ""}

    # ── Paso 2: Extracción de items con GPT-4o ────────────────────────────────
    # Usamos gpt-4o (no mini) para máxima precisión en interpretación de montos
    response = await client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Contexto: {contexto}.\nTranscripción: {transcripcion}"},
        ],
        temperature=0,                          # respuesta determinista
        max_tokens=600,                         # suficiente para ~10 items
        response_format={"type": "json_object"},
    )

    content = response.choices[0].message.content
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
