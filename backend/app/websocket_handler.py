# [APRENDE] Un WebSocket es una conexión que queda ABIERTA entre el celular y
# el servidor, para que el servidor pueda "empujar" mensajes sin que la app
# pregunte (polling). Como Lambda no puede mantener conexiones abiertas, API
# Gateway WebSocket las sostiene por nosotros y solo invoca a esta Lambda en
# tres momentos: $connect, $disconnect y $default (mensaje entrante).
"""
Lambda SEPARADO para las rutas de WebSocket ($connect / $disconnect / por
defecto) de la API de tiempo real. Se despliega como una función Lambda
distinta (caseritoai-ws) pero usando la MISMA imagen de Docker que el
backend principal (Dockerfile.lambda) — solo cambia el comando/handler
configurado en esa función (ver README_DEPLOY.md, sección de WebSocket).
No hace falta un pipeline de build separado.

No usa Mangum ni FastAPI a propósito: el evento que manda API Gateway
WebSocket API tiene una forma completamente distinta a un request HTTP
normal (event["requestContext"]["routeKey"], sin path/method), así que se
maneja el evento crudo acá, sin pasar por el ASGI de la app principal.

No consulta Postgres: el JWT ya trae negocio_id embebido (ver
create_access_token en app/api/v1/endpoints/auth.py) — decodificarlo
alcanza para saber a qué negocio pertenece la conexión, sin abrir una
conexión a Neon en un Lambda que se invoca en cada conexión/reconexión de
cada dispositivo (potencialmente mucho más seguido que requests normales).
"""
import logging
from datetime import datetime, timezone

import boto3

from app.core.config import settings
from app.core.security import decode_token, hash_token
from app.services import sesion_cache

logger = logging.getLogger(__name__)

_dynamodb = boto3.resource("dynamodb", region_name=settings.AWS_REGION)


def _tabla_conexiones():
    return _dynamodb.Table(settings.AWS_DYNAMODB_TABLE_CONEXIONES)


def _conectar(event: dict) -> dict:
    connection_id = event["requestContext"]["connectionId"]

    # El WebSocket estándar de React Native no permite mandar headers
    # custom en el handshake — el JWT viaja como query param en la URL de
    # conexión (wss://.../production?token=...), por eso se lee de acá y
    # no de un header Authorization.
    query_params = event.get("queryStringParameters") or {}
    token = query_params.get("token")

    if not token:
        return {"statusCode": 401, "body": "Falta token"}

    payload = decode_token(token)
    if not payload or "negocio_id" not in payload:
        return {"statusCode": 401, "body": "Token inválido o expirado"}

    # [v2] Rechaza dispositivos cuya sesión fue revocada (logout, cambio de
    # contraseña, expulsado por el admin o por el límite de dispositivos),
    # consultando SOLO Redis (lápida cai:rev:*) — se mantiene la decisión de
    # no abrir conexión a Neon desde este Lambda. Si Redis no está
    # configurado o no responde, se permite la conexión (comportamiento v1):
    # el WebSocket solo empuja avisos de "refrescar", los datos en sí los
    # sigue protegiendo la API, que sí valida contra Postgres.
    if sesion_cache.estado_sync(hash_token(token), payload.get("sub", "")) == sesion_cache.REVOCADA:
        return {"statusCode": 401, "body": "Sesión cerrada"}

    _tabla_conexiones().put_item(Item={
        "connection_id": connection_id,
        "negocio_id": payload["negocio_id"],
        "usuario_id": payload.get("sub", ""),
        "connected_at": datetime.now(timezone.utc).isoformat(),
    })
    return {"statusCode": 200}


def _desconectar(event: dict) -> dict:
    connection_id = event["requestContext"]["connectionId"]
    try:
        _tabla_conexiones().delete_item(Key={"connection_id": connection_id})
    except Exception as e:
        # No es crítico: si esto falla, realtime_service.notificar_negocio
        # igual limpia la fila la próxima vez que intente notificar y
        # reciba GoneException de API Gateway.
        logger.warning("Error al limpiar conexión %s en $disconnect: %s", connection_id, e)
    return {"statusCode": 200}


def _default(event: dict) -> dict:
    # Por ahora este canal es solo push del servidor hacia los
    # dispositivos — no esperamos mensajes entrantes del cliente. Se
    # responde 200 para no cerrar la conexión si el cliente manda algo
    # (ej. un ping de keepalive de React Native).
    return {"statusCode": 200}


def handler(event: dict, context) -> dict:
    route = event.get("requestContext", {}).get("routeKey")
    if route == "$connect":
        return _conectar(event)
    if route == "$disconnect":
        return _desconectar(event)
    return _default(event)
