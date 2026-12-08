# [APRENDE] Lado "emisor" del tiempo real: cuando la API guarda algo, busca en
# DynamoDB qué celulares del mismo negocio están conectados y les envía un
# aviso por API Gateway (post_to_connection). DynamoDB y no Postgres porque
# son datos efímeros y de escritura muy frecuente (conectar/desconectar).
"""
Notificaciones en tiempo real vía WebSocket (API Gateway WebSocket API).

Cómo funciona de punta a punta:
  1. Cada dispositivo, al loguearse, abre un WebSocket contra la API de
     tiempo real (Lambda separado, ver app/websocket_handler.py) pasando su
     JWT como query param. Ese Lambda guarda {connection_id, negocio_id} en
     DynamoDB (tabla settings.AWS_DYNAMODB_TABLE_CONEXIONES).
  2. Cuando este backend (el Lambda principal, vía Mangum/FastAPI) escribe
     algo relevante (nuevo cliente, movimiento, venta...), llama a
     notificar_negocio() acá abajo.
  3. notificar_negocio() busca en DynamoDB todas las conexiones activas de
     ESE negocio (GSI por negocio_id) y le hace "post_to_connection" a cada
     una — eso es lo que efectivamente empuja el mensaje al celular, sin
     que la app tenga que preguntar (poll) nada.
  4. Si una conexión ya no existe (el cliente cerró la app sin que
     $disconnect alcance a correr), API Gateway devuelve GoneException
     (410) — se borra esa fila de DynamoDB ahí mismo, autolimpieza.

Si WS_MANAGEMENT_ENDPOINT no está configurado (WebSocket no desplegado
todavía, o entorno local sin esta infraestructura), notificar_negocio() no
hace nada — el resto de la app sigue funcionando exactamente igual, solo
sin el empujón en tiempo real.
"""
import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Optional
from uuid import UUID

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import settings

logger = logging.getLogger(__name__)

# [v2.1] Rendimiento: antes cada guardado (crear cliente, fiado, venta...)
# esperaba aquí, en serie y BLOQUEANDO el servidor: crear el cliente de API
# Gateway desde cero (lo más caro), consultar DynamoDB y enviar el aviso a
# cada celular uno por uno. Además, un error que no fuera ClientError (red,
# timeout) convertía en "Error al guardar" algo que SÍ se había guardado.
# Ahora: clientes boto3 reutilizados entre peticiones, avisos en paralelo,
# tiempos cortos, y ningún fallo del aviso puede romper el guardado.
_CFG = Config(connect_timeout=2, read_timeout=2, retries={"max_attempts": 1})
_dynamodb = boto3.resource("dynamodb", region_name=settings.AWS_REGION, config=_CFG)
_gestion = None
_hilos = ThreadPoolExecutor(max_workers=8, thread_name_prefix="ws")


def _tabla_conexiones():
    return _dynamodb.Table(settings.AWS_DYNAMODB_TABLE_CONEXIONES)


def _cliente_gestion():
    global _gestion
    if _gestion is None:
        _gestion = boto3.client("apigatewaymanagementapi", endpoint_url=settings.WS_MANAGEMENT_ENDPOINT,
                                region_name=settings.AWS_REGION, config=_CFG)
    return _gestion


def _enviar(tabla, connection_id: str, mensaje: bytes) -> None:
    try:
        _cliente_gestion().post_to_connection(ConnectionId=connection_id, Data=mensaje)
    except ClientError as e:
        codigo = e.response.get("Error", {}).get("Code", "")
        if codigo in ("GoneException", "410"):
            # El dispositivo ya no está conectado (cerró la app sin pasar por
            # $disconnect): se limpia la fila muerta.
            try:
                tabla.delete_item(Key={"connection_id": connection_id})
            except Exception:
                pass
        else:
            logger.warning("Fallo al notificar conexión %s: %s", connection_id, e)
    except Exception as e:
        logger.warning("Fallo al notificar conexión %s: %s", connection_id, e)


def _notificar_sync(negocio_id: str, mensaje: bytes) -> None:
    tabla = _tabla_conexiones()
    # Privacidad entre negocios: SOLO las conexiones de este negocio_id (el
    # negocio_id de la conexión sale del JWT verificado en $connect).
    respuesta = tabla.query(IndexName="negocio_id-index",
                            KeyConditionExpression=Key("negocio_id").eq(negocio_id))
    conexiones = [i["connection_id"] for i in respuesta.get("Items", []) if i.get("negocio_id") == negocio_id]
    if not conexiones:
        return
    list(_hilos.map(lambda c: _enviar(tabla, c, mensaje), conexiones))


async def notificar_negocio(negocio_id: UUID | str, tipo: str, data: Optional[dict] = None) -> None:
    """
    Avisa "algo cambió, revisa" a todos los celulares conectados de UN negocio.

    `tipo` identifica qué cambió (ej. "cliente_creado", "movimiento_creado") —
    el frontend lo usa para decidir qué pantalla refrescar; el payload va
    liviano a propósito y el dispositivo vuelve a pedir los datos por la API.
    Nunca lanza excepción: el dato ya está guardado aunque el aviso falle.
    """
    if not settings.WS_MANAGEMENT_ENDPOINT:
        return  # WebSocket no configurado en este entorno — no-op silencioso
    mensaje = json.dumps({"tipo": tipo, "data": data or {}}, default=str).encode("utf-8")
    try:
        await asyncio.wait_for(asyncio.to_thread(_notificar_sync, str(negocio_id), mensaje), timeout=3)
    except Exception as e:
        logger.warning("Aviso en tiempo real no enviado (negocio_id=%s, tipo=%s): %s", negocio_id, tipo, e)
