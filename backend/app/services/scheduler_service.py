"""
Job diario de vencimientos de suscripción.

Sin infraestructura nueva (no hay worker/Celery separado en docker-compose):
corre como una tarea de fondo dentro del mismo proceso de la API, arrancada
en el lifespan de main.py. Se despierta una vez al día y:

  1. Avisa por email 2 días antes del vencimiento (una sola vez).
  2. Avisa por email 1 día antes del vencimiento (una sola vez).
  3. Corta el servicio automáticamente el día que vence: pasa el estado a
     VENCIDA (no espera a que el usuario intente una operación) y avisa por
     email. No se borra ningún dato — solo cambia el estado, que es lo que
     usa /auth/login para bloquear el acceso.
"""
import asyncio
import logging
from datetime import date, datetime, timedelta

from sqlalchemy import select

from app.db.base import AsyncSessionLocal
from app.models.negocio import Negocio
from app.models.suscripcion import Suscripcion, EstadoSuscripcion
from app.models.usuario import Usuario
from app.services.email_service import enviar_recordatorio_vencimiento, enviar_aviso_plan_vencido, enviar_recordatorio_prueba

logger = logging.getLogger(__name__)


async def _url_pago(db, negocio_id, origen: str = "correo"):
    """[v2.3] Enlace de pago seguro (página /pagar de la landing) para el correo.
    Si falla, el correo sale igual con el WhatsApp de soporte."""
    try:
        from app.services import enlace_pago
        _, url, _ = await enlace_pago.crear(db, negocio_id, origen=origen)
        return url
    except Exception:
        logger.exception("No se pudo crear el enlace de pago (negocio_id=%s)", negocio_id)
        return None

# Hora local (aprox.) a la que corre el job cada día. No es crítico que sea
# exacta — lo importante es que corra una vez al día.
HORA_EJECUCION = 9  # 9:00 am


async def _admins_del_negocio(db, negocio_id) -> list[Usuario]:
    result = await db.execute(
        select(Usuario).where(Usuario.negocio_id == negocio_id, Usuario.es_admin == True, Usuario.activo == True)
    )
    admins = list(result.scalars().all())
    if admins:
        return admins
    # Fallback: si por alguna razón no hay admin activo, avisar a cualquier
    # usuario activo del negocio para no dejar a nadie sin aviso.
    result2 = await db.execute(
        select(Usuario).where(Usuario.negocio_id == negocio_id, Usuario.activo == True).limit(1)
    )
    return list(result2.scalars().all())


async def _recordar_pruebas(db, hoy: date) -> None:
    from app.services import planes_service
    result = await db.execute(select(Suscripcion).where(
        Suscripcion.estado == EstadoSuscripcion.TRIAL,
        Suscripcion.negocio_id.in_(select(Negocio.id).where(Negocio.activo == True)),  # noqa: E712
        (Suscripcion.recordatorio_2d_enviado == False) | (Suscripcion.recordatorio_1d_enviado == False)))  # noqa: E712
    for sus in result.scalars().all():
        if await planes_service.revisar_prueba(db, sus, hoy):
            continue                                        # ya terminó: lo corta el flujo normal
        fin = sus.trial_inicio + timedelta(days=sus.trial_dias or 0)
        restantes = (fin - hoy).days
        if restantes == 2 and not sus.recordatorio_2d_enviado:
            campo = "recordatorio_2d_enviado"
        elif restantes == 1 and not sus.recordatorio_1d_enviado:
            campo = "recordatorio_1d_enviado"
        else:
            continue
        premio = await planes_service.progreso_premio(db, sus)
        url_pago = await _url_pago(db, sus.negocio_id)
        for admin in await _admins_del_negocio(db, sus.negocio_id):
            try:
                await enviar_recordatorio_prueba(to_email=admin.email, nombre=admin.nombre, dias_restantes=restantes,
                                                 fecha_fin=fin, premio=premio, url_pago=url_pago)
            except Exception:
                logger.exception("Error enviando recordatorio de prueba (negocio_id=%s)", sus.negocio_id)
        setattr(sus, campo, True)
        if campo == "recordatorio_1d_enviado":
            sus.recordatorio_2d_enviado = True
    await db.commit()


async def revisar_suscripciones() -> None:
    """Una pasada del job. Pensado para poder llamarse también manualmente/en tests."""
    hoy = date.today()

    async with AsyncSessionLocal() as db:
        # ── [v2.3] Seguridad: cifrar claves secretas de Culqi guardadas en texto plano ──
        try:
            from app.core.cifrado import cifrar_pendientes
            await cifrar_pendientes(db)
        except Exception:
            logger.exception("No se pudieron cifrar las claves secretas pendientes")
            await db.rollback()

        # ── 0. [v2.2] Prueba gratuita: aviso a 2 días y el último día ───────
        await _recordar_pruebas(db, hoy)

        # ── 1. Recordatorio a 2 días ────────────────────────────────────────
        result = await db.execute(
            select(Suscripcion).where(
                Suscripcion.estado == EstadoSuscripcion.ACTIVA,
                # [v2] no recordar ni cobrar a negocios en proceso de eliminación
                Suscripcion.negocio_id.in_(select(Negocio.id).where(Negocio.activo == True)),
                Suscripcion.fecha_vencimiento == hoy + timedelta(days=2),
                Suscripcion.recordatorio_2d_enviado == False,
            )
        )
        for suscripcion in result.scalars().all():
            admins = await _admins_del_negocio(db, suscripcion.negocio_id)
            url_pago = await _url_pago(db, suscripcion.negocio_id)
            for admin in admins:
                try:
                    await enviar_recordatorio_vencimiento(
                        to_email=admin.email, nombre=admin.nombre, dias_restantes=2,
                        fecha_vencimiento=suscripcion.fecha_vencimiento,
                        nombre_plan=suscripcion.plan_nombre or "CaseritoAI", url_pago=url_pago,
                    )
                except Exception:
                    logger.exception("Error enviando recordatorio 2d (negocio_id=%s)", suscripcion.negocio_id)
            suscripcion.recordatorio_2d_enviado = True

        # ── 2. Recordatorio a 1 día ─────────────────────────────────────────
        result = await db.execute(
            select(Suscripcion).where(
                Suscripcion.estado == EstadoSuscripcion.ACTIVA,
                # [v2] no recordar ni cobrar a negocios en proceso de eliminación
                Suscripcion.negocio_id.in_(select(Negocio.id).where(Negocio.activo == True)),
                Suscripcion.fecha_vencimiento == hoy + timedelta(days=1),
                Suscripcion.recordatorio_1d_enviado == False,
            )
        )
        for suscripcion in result.scalars().all():
            admins = await _admins_del_negocio(db, suscripcion.negocio_id)
            url_pago = await _url_pago(db, suscripcion.negocio_id)
            for admin in admins:
                try:
                    await enviar_recordatorio_vencimiento(
                        to_email=admin.email, nombre=admin.nombre, dias_restantes=1,
                        fecha_vencimiento=suscripcion.fecha_vencimiento,
                        nombre_plan=suscripcion.plan_nombre or "CaseritoAI", url_pago=url_pago,
                    )
                except Exception:
                    logger.exception("Error enviando recordatorio 1d (negocio_id=%s)", suscripcion.negocio_id)
            suscripcion.recordatorio_1d_enviado = True

        # ── 3. Corte automático — ya venció ─────────────────────────────────
        result = await db.execute(
            select(Suscripcion).where(
                Suscripcion.estado == EstadoSuscripcion.ACTIVA,
                # [v2] no recordar ni cobrar a negocios en proceso de eliminación
                Suscripcion.negocio_id.in_(select(Negocio.id).where(Negocio.activo == True)),
                Suscripcion.fecha_vencimiento < hoy,
            )
        )
        for suscripcion in result.scalars().all():
            suscripcion.estado = EstadoSuscripcion.VENCIDA
            admins = await _admins_del_negocio(db, suscripcion.negocio_id)
            url_pago = await _url_pago(db, suscripcion.negocio_id)
            for admin in admins:
                try:
                    await enviar_aviso_plan_vencido(
                        to_email=admin.email, nombre=admin.nombre,
                        nombre_plan=suscripcion.plan_nombre or "CaseritoAI", url_pago=url_pago,
                    )
                except Exception:
                    logger.exception("Error enviando aviso de vencimiento (negocio_id=%s)", suscripcion.negocio_id)
            logger.info("Suscripción cortada por vencimiento — negocio_id=%s", suscripcion.negocio_id)

        await db.commit()


def _segundos_hasta_proxima_ejecucion() -> float:
    ahora = datetime.now()
    proxima = ahora.replace(hour=HORA_EJECUCION, minute=0, second=0, microsecond=0)
    if proxima <= ahora:
        proxima += timedelta(days=1)
    return (proxima - ahora).total_seconds()


async def iniciar_scheduler_suscripciones() -> None:
    """
    Tarea de fondo de larga duración — se lanza una vez al arrancar la app
    (ver lifespan en main.py) y corre para siempre, una pasada por día.
    """
    # Corre una vez al arrancar (no esperar hasta la próxima hora fija) para
    # no dejar negocios vencidos sin cortar si el contenedor estuvo caído.
    try:
        await revisar_suscripciones()
    except Exception:
        logger.exception("Error en la primera revisión de suscripciones al arrancar")

    while True:
        espera = _segundos_hasta_proxima_ejecucion()
        logger.info("Próxima revisión de suscripciones en %.0f minutos", espera / 60)
        await asyncio.sleep(espera)
        try:
            await revisar_suscripciones()
        except Exception:
            logger.exception("Error en la revisión diaria de suscripciones")
