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
import logging
from typing import Optional
from uuid import UUID

import json

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from app.core.config import settings

logger = logging.getLogger(__name__)

_dynamodb = boto3.resource("dynamodb", region_name=settings.AWS_REGION)


def _tabla_conexiones():
    return _dynamodb.Table(settings.AWS_DYNAMODB_TABLE_CONEXIONES)


async def notificar_negocio(negocio_id: UUID | str, tipo: str, data: Optional[dict] = None) -> None:
    """
    Empuja un evento a todos los dispositivos conectados de un negocio.

    `tipo` identifica qué cambió (ej. "cliente_actualizado",
    "movimiento_creado", "venta_creada") — el frontend lo usa para decidir
    qué pantalla refrescar, no para traer los datos completos (el payload
    va liviano a propósito; el dispositivo vuelve a pedir los datos reales
    por la API normal, esto solo avisa "algo cambió, revisa").
    """
    if not settings.WS_MANAGEMENT_ENDPOINT:
        return  # WebSocket no configurado en este entorno — no-op silencioso

    try:
        tabla = _tabla_conexiones()
        respuesta = tabla.query(
            IndexName="negocio_id-index",
            KeyConditionExpression=Key("negocio_id").eq(str(negocio_id)),
        )
        conexiones = respuesta.get("Items", [])
    except ClientError as e:
        logger.warning("No se pudo consultar conexiones activas de negocio_id=%s: %s", negocio_id, e)
        return

    if not conexiones:
        return

    cliente_gestion = boto3.client(
        "apigatewaymanagementapi",
        endpoint_url=settings.WS_MANAGEMENT_ENDPOINT,
        region_name=settings.AWS_REGION,
    )

    mensaje = json.dumps({"tipo": tipo, "data": data or {}}).encode("utf-8")

    for item in conexiones:
        connection_id = item["connection_id"]
        try:
            cliente_gestion.post_to_connection(ConnectionId=connection_id, Data=mensaje)
        except ClientError as e:
            codigo = e.response.get("Error", {}).get("Code", "")
            if codigo in ("GoneException", "410"):
                # El dispositivo ya no está conectado (cerró la app sin
                # pasar por $disconnect) — limpia la fila muerta.
                try:
                    tabla.delete_item(Key={"connection_id": connection_id})
                except ClientError:
                    pass
            else:
                logger.warning("Fallo al notificar conexión %s: %s", connection_id, e)
