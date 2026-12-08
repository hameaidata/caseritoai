# [APRENDE] Patrón "cache-aside": se consulta primero la caché (Redis, en
# memoria, ~1-3 ms) y, si no está ahí, la fuente de verdad (Postgres), y se
# guarda el resultado en la caché para la próxima vez. El TTL (tiempo de vida)
# hace que la caché expire sola. La "lápida" (tombstone) es un registro que
# dice "esto fue BORRADO", útil para quien no puede consultar Postgres.
"""
[v2] Caché de sesiones en Redis (Upstash, `rediss://`).

Por qué existe
--------------
En v1 las sesiones se guardaban en Postgres (tabla `sesiones_usuario`) pero
NINGÚN request las verificaba: logout, cambio/recuperación de contraseña,
"cerrar sesiones" del admin y el límite de dispositivos por negocio solo
marcaban `activo=False` en la tabla, y el JWT seguía funcionando hasta 7 días.

Diseño (Postgres = fuente de verdad, Redis = capa rápida)
---------------------------------------------------------
  cai:sess:{sha256(token)} = "{usuario_id}|{negocio_id}"
      Sesión activa. TTL = min(vencimiento del token, SESSION_CACHE_TTL_SECONDS)
      → aunque una revocación fallara en Redis, Postgres se vuelve a consultar
        como máximo cada SESSION_CACHE_TTL_SECONDS (red de seguridad).
  cai:rev:{sha256(token)} = "1"
      Lápida de sesión revocada. TTL = vida máxima del token. Permite que el
      Lambda de WebSocket (que NO consulta Postgres a propósito) rechace
      dispositivos revocados, y que la API los rechace sin tocar Postgres.

Por request (app/api/v1/deps.py):
  1. Redis dice "activa"   → OK sin consultar `sesiones_usuario`.
  2. Redis dice "revocada" → 401 inmediato.
  3. Redis no la conoce o no responde → se consulta Postgres; si está activa
     se vuelve a cachear. Nunca se acepta una sesión que Postgres no avale.

Tolerancia a fallos: si REDIS_URL está vacío o Upstash no responde (timeouts
cortos, REDIS_TIMEOUT_SECONDS), todo sigue funcionando contra Postgres. Redis
acelera y extiende la revocación al WebSocket; nunca es un punto único de falla.

Lambda + asyncio: Mangum puede ejecutar invocaciones en event loops
distintos, y un cliente redis.asyncio queda atado al loop donde se creó. Por
eso el cliente async se recrea si cambia el loop (ver _cliente_async).
"""
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Iterable, Optional
from uuid import UUID

from app.core.config import settings

logger = logging.getLogger(__name__)

try:  # la dependencia es opcional en tiempo de ejecución
    import redis as redis_sync
    import redis.asyncio as redis_async
except ImportError:  # pragma: no cover
    redis_sync = None
    redis_async = None

PREFIJO_SESION = "cai:sess:"
PREFIJO_REVOCADA = "cai:rev:"

ACTIVA = "activa"
REVOCADA = "revocada"
DESCONOCIDA = "desconocida"

_cliente: "redis_async.Redis | None" = None
_cliente_loop: Optional[asyncio.AbstractEventLoop] = None
_cliente_sync: "redis_sync.Redis | None" = None


def habilitado() -> bool:
    return bool(settings.REDIS_URL) and redis_async is not None


def _opciones() -> dict:
    t = settings.REDIS_TIMEOUT_SECONDS
    return dict(
        decode_responses=True,
        socket_timeout=t,
        socket_connect_timeout=t,
        retry_on_timeout=False,
        health_check_interval=30,
    )


# [v2.1] Cortocircuito: si Redis falla (caído, DNS, sin red), se deja de
# intentar durante PAUSA_TRAS_FALLO segundos y se valida directo en Postgres.
# Antes cada petición volvía a esperar el timeout de Redis → app lenta.
PAUSA_TRAS_FALLO = 60.0
_pausa_hasta = 0.0


def _pausar(e: Exception) -> None:
    global _pausa_hasta, _cliente, _cliente_sync
    _pausa_hasta = time.monotonic() + PAUSA_TRAS_FALLO
    _cliente = None
    _cliente_sync = None
    logger.warning("Redis no disponible; se usa Postgres durante %ss: %s", int(PAUSA_TRAS_FALLO), e)


def _en_pausa() -> bool:
    return time.monotonic() < _pausa_hasta


def _cliente_async(ignorar_pausa: bool = False):
    global _cliente, _cliente_loop
    if not habilitado() or (_en_pausa() and not ignorar_pausa):
        return None
    loop = asyncio.get_running_loop()
    if _cliente is None or _cliente_loop is not loop:
        _cliente = redis_async.from_url(settings.REDIS_URL, **_opciones())
        _cliente_loop = loop
    return _cliente


def _cliente_sincrono():
    global _cliente_sync
    if not habilitado() or _en_pausa():
        return None
    if _cliente_sync is None:
        _cliente_sync = redis_sync.from_url(settings.REDIS_URL, **_opciones())
    return _cliente_sync


def _segundos_hasta(expires_at: Optional[datetime]) -> int:
    tope = settings.SESSION_CACHE_TTL_SECONDS
    if expires_at is None:
        return tope
    if expires_at.tzinfo is None:  # se guardan con datetime.utcnow()
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    restante = int((expires_at - datetime.now(timezone.utc)).total_seconds())
    return max(0, min(restante, tope))


def _vida_token_segundos() -> int:
    return settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60


def _interpretar(valor: Optional[str], revocada: int, usuario_id) -> str:
    if revocada:
        return REVOCADA
    if valor and valor.split("|", 1)[0] == str(usuario_id):
        return ACTIVA
    return DESCONOCIDA


async def estado(token_hash: str, usuario_id) -> Optional[str]:
    """ACTIVA / REVOCADA / DESCONOCIDA, o None si Redis no está disponible."""
    cliente = _cliente_async()
    if cliente is None:
        return None
    try:
        async with cliente.pipeline(transaction=False) as p:
            p.get(PREFIJO_SESION + token_hash)
            p.exists(PREFIJO_REVOCADA + token_hash)
            valor, revocada = await p.execute()
        return _interpretar(valor, revocada, usuario_id)
    except Exception as e:
        _pausar(e)
        logger.warning("Redis no disponible al validar sesión (se usa Postgres): %s", e)
        return None


def estado_sync(token_hash: str, usuario_id) -> Optional[str]:
    """Versión síncrona para el Lambda de WebSocket (no usa asyncio)."""
    cliente = _cliente_sincrono()
    if cliente is None:
        return None
    try:
        p = cliente.pipeline(transaction=False)
        p.get(PREFIJO_SESION + token_hash)
        p.exists(PREFIJO_REVOCADA + token_hash)
        valor, revocada = p.execute()
        return _interpretar(valor, revocada, usuario_id)
    except Exception as e:
        _pausar(e)
        logger.warning("Redis no disponible en WebSocket (se permite la conexión): %s", e)
        return None


async def registrar(token_hash: str, usuario_id: UUID | str, negocio_id: UUID | str,
                    expires_at: Optional[datetime]) -> None:
    """Cachea una sesión activa. Llamar DESPUÉS del commit en Postgres."""
    cliente = _cliente_async()
    ttl = _segundos_hasta(expires_at)
    if cliente is None or ttl <= 0:
        return
    try:
        await cliente.set(PREFIJO_SESION + token_hash, f"{usuario_id}|{negocio_id}", ex=ttl)
    except Exception as e:
        _pausar(e)
        logger.warning("No se pudo cachear la sesión en Redis: %s", e)


async def revocar(token_hashes: Iterable[str]) -> None:
    """Borra las sesiones del caché y deja lápida. Llamar DESPUÉS del commit."""
    hashes = [h for h in token_hashes if h]
    # [v2.1] La revocación se intenta SIEMPRE, aunque Redis esté en pausa por
    # un fallo reciente: es rara (logout/expulsar) y un celular expulsado no
    # debe seguir operando con una sesión que quedó en caché.
    cliente = _cliente_async(ignorar_pausa=True)
    if cliente is None or not hashes:
        return
    try:
        async with cliente.pipeline(transaction=False) as p:
            for h in hashes:
                p.delete(PREFIJO_SESION + h)
                p.set(PREFIJO_REVOCADA + h, "1", ex=_vida_token_segundos())
            await p.execute()
    except Exception as e:
        _pausar(e)
        # La red de seguridad es el TTL corto de cai:sess:* (ver docstring)
        logger.error("No se pudieron revocar %d sesiones en Redis: %s", len(hashes), e)
