"""
Endpoint para disparar jobs periódicos desde un cron EXTERNO al proceso.

Por qué existe: en plataformas que escalan a cero (Cloud Run, Render free,
Railway) una tarea de fondo tipo `asyncio.create_task` corriendo dentro del
propio proceso de la API no es confiable — si no hay tráfico, el contenedor
se apaga y la tarea muere con él, silenciosamente. Para que el job diario de
vencimientos de suscripción funcione igual de bien en un modelo "pago por
uso" que en un servidor siempre encendido, lo disparamos con un cron externo
gratuito (ver .github/workflows/cron-suscripciones.yml) que hace un POST acá.

Seguridad: no es un endpoint de usuario, así que no usa JWT — se protege con
un secreto compartido (CRON_SECRET) enviado en el header `X-Cron-Secret`,
comparado con `secrets.compare_digest` para evitar timing attacks. Si
CRON_SECRET no está configurado en el entorno, el endpoint rechaza todo
(falla segura: nunca queda abierto por accidente).
"""
import secrets as secrets_module

from fastapi import APIRouter, Header, HTTPException, status

from app.core.config import settings
from app.services.scheduler_service import revisar_suscripciones
from app.db.base import AsyncSessionLocal
from app.services.cuenta_service import purgar_negocios_vencidos

router = APIRouter(prefix="/cron", tags=["cron"])


def _verificar_secreto(x_cron_secret: str | None) -> None:
    if not settings.CRON_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="CRON_SECRET no configurado — endpoint de cron deshabilitado por seguridad.",
        )
    if not x_cron_secret or not secrets_module.compare_digest(x_cron_secret, settings.CRON_SECRET):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Secreto de cron inválido")


@router.post("/revisar-suscripciones")
async def endpoint_revisar_suscripciones(x_cron_secret: str | None = Header(default=None)):
    """
    Dispara una pasada del job de vencimientos: recordatorios 2d/1d antes +
    corte automático de suscripciones vencidas. Idempotente — llamarlo varias
    veces el mismo día no reenvía recordatorios ya marcados como enviados.
    """
    _verificar_secreto(x_cron_secret)
    await revisar_suscripciones()
    # [v2] Google Play: borrado definitivo de los negocios cuyo plazo de 30
    # días de gracia ya venció (ver app/services/cuenta_service.py).
    async with AsyncSessionLocal() as db:
        purgados = await purgar_negocios_vencidos(db)
    return {"status": "ok", "negocios_eliminados": purgados}
