"""
[v2.3] Cobro de un plan con Culqi y activación del plan — compartido por:
  - POST /suscripcion/pagar          (app anterior, con sesión)
  - POST /pagos/enlace/{token}/cobrar (página /pagar de la landing, con enlace firmado)
  - POST /pagos/webhook/culqi         (respaldo: Culqi avisa un cargo exitoso)

Seguridad:
- El monto sale SIEMPRE del plan en la BD, nunca del cliente.
- La clave secreta de Culqi nunca sale del backend.
- Un mismo cargo (culqi_charge_id) activa el plan una sola vez (idempotente).
"""
import logging
from datetime import date, timedelta
from typing import Optional
from uuid import UUID

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.configuracion import ConfiguracionNegocio
from app.models.negocio import Negocio
from app.models.suscripcion import Suscripcion, PagoSuscripcion, EstadoSuscripcion
from app.models.usuario import Usuario
from app.services import dispositivos, planes_service
from app.services.realtime_service import notificar_negocio

logger = logging.getLogger(__name__)

CULQI_API = "https://api.culqi.com/v2"
_PLACEHOLDER_SK = "sk_test_..."


def nombre_plan(plan) -> str:
    return f"{plan.nombre} ({plan.dispositivos} disp.)"


def clave_secreta_valida(secret_key: Optional[str]) -> bool:
    return bool(secret_key) and secret_key != _PLACEHOLDER_SK and secret_key.startswith(("sk_test_", "sk_live_"))


def extraer_mensaje_error(response: httpx.Response) -> str:
    """'user_message' de Culqi (en español) o un mensaje genérico si no es JSON."""
    try:
        body = response.json()
    except ValueError:
        return "No se pudo procesar el pago. Intenta de nuevo en unos minutos."
    return (
        body.get("user_message")
        or body.get("merchant_message")
        or "El banco rechazó el pago. Verifica los datos de tu tarjeta o intenta con otra."
    )


def cargo_exitoso(charge: dict) -> bool:
    """Un cargo de Culqi cobrado: outcome.type 'venta_exitosa' o state 'Exitosa'."""
    outcome = (charge.get("outcome") or {}).get("type")
    estado = (charge.get("state") or "").lower()
    return outcome == "venta_exitosa" or estado == "exitosa"


async def crear_cargo(*, plan, negocio_id, email: str, nombre: Optional[str], culqi_token: str,
                      device_finger_print_id: Optional[str] = None, authentication_3DS: Optional[dict] = None,
                      metadata_extra: Optional[dict] = None, usuario_id=None) -> dict:
    """Llama a Culqi. Devuelve {"requiere_3ds": True, "mensaje"} o {"requiere_3ds": False, "charge": {...}}.
    Lanza HTTPException con un mensaje apto para el usuario si no se cobró."""
    precio_cents = plan.precio_cents
    _, secret_key = planes_service.claves_culqi(plan.cuenta_culqi)
    if not clave_secreta_valida(secret_key):
        logger.error("Intento de cobro sin clave secreta de Culqi válida (negocio_id=%s, cuenta=%s)",
                     negocio_id, plan.cuenta_culqi_id)
        raise HTTPException(status_code=503, detail="Los pagos no están disponibles en este momento. Contáctanos por WhatsApp.")

    partes = (nombre or "").strip().split(" ", 1)
    metadata = {
        "negocio_id": str(negocio_id),
        "plan": nombre_plan(plan),
        "plan_id": str(plan.id),
        "dispositivos": plan.dispositivos,
    }
    if usuario_id:
        metadata["usuario_id"] = str(usuario_id)
    if metadata_extra:
        metadata.update(metadata_extra)
    payload = {
        "amount": precio_cents,
        "currency_code": "PEN",
        "email": email,
        "source_id": culqi_token,
        "description": f"CaseritoAI - {nombre_plan(plan)}",
        "capture": True,
        "metadata": metadata,
        "antifraud_details": {
            "email": email,
            "first_name": partes[0] if partes and partes[0] else None,
            "last_name": partes[1] if len(partes) > 1 else None,
            "country_code": "PE",
        },
    }
    # 3D Secure: la huella va en TODOS los intentos; authentication_3DS solo en el reintento.
    if device_finger_print_id:
        payload["antifraud_details"]["device_finger_print_id"] = device_finger_print_id
    if authentication_3DS:
        payload["authentication_3DS"] = authentication_3DS

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{CULQI_API}/charges",
                headers={"Authorization": f"Bearer {secret_key}", "Content-Type": "application/json"},
                json=payload,
            )
    except httpx.TimeoutException:
        logger.error("Timeout al conectar con Culqi (negocio_id=%s)", negocio_id)
        raise HTTPException(status_code=504, detail="El pago está tardando demasiado. Intenta de nuevo en unos minutos.")
    except httpx.RequestError as e:
        logger.error("Error de red al conectar con Culqi (negocio_id=%s): %s", negocio_id, e)
        raise HTTPException(status_code=502, detail="No pudimos conectar con la pasarela de pago. Intenta de nuevo.")

    # HTTP 200 = Culqi NO cobró todavía: el banco exige 3D Secure.
    if response.status_code == 200 and not authentication_3DS:
        logger.info("Culqi pide 3DS (negocio_id=%s): %s", negocio_id, response.text[:300])
        return {"requiere_3ds": True,
                "mensaje": "Tu banco necesita confirmar que eres tú. Sigue las instrucciones en pantalla."}

    if response.status_code != 201:
        logger.warning("Cobro rechazado por Culqi (negocio_id=%s, status=%s): %s",
                       negocio_id, response.status_code, response.text[:500])
        raise HTTPException(status_code=402, detail=extraer_mensaje_error(response))

    charge = response.json()
    if charge.get("state") and charge["state"] not in ("Exitosa", "exitosa"):
        logger.warning("Cargo Culqi con state inesperado (negocio_id=%s): %s", negocio_id, charge.get("state"))
        raise HTTPException(status_code=402, detail=charge.get("user_message") or "El pago no pudo confirmarse. Intenta de nuevo.")
    return {"requiere_3ds": False, "charge": charge}


async def pago_ya_registrado(db: AsyncSession, charge_id: Optional[str]) -> bool:
    if not charge_id:
        return False
    r = await db.execute(select(PagoSuscripcion.id).where(PagoSuscripcion.culqi_charge_id == charge_id))
    return r.first() is not None


async def activar_plan(db: AsyncSession, *, suscripcion: Suscripcion, plan, charge_id: Optional[str],
                       token_hash_actual: Optional[str] = None) -> list:
    """Activa/renueva el plan y registra el pago (SIN commit). Devuelve las sesiones
    cerradas por exceder el nuevo límite de dispositivos (revocarlas tras el commit)."""
    hoy = date.today()
    # Renovación anticipada: si el plan sigue vigente, los días se suman al vencimiento actual.
    desde = hoy
    if (suscripcion.estado == EstadoSuscripcion.ACTIVA and suscripcion.fecha_vencimiento
            and suscripcion.fecha_vencimiento > hoy):
        desde = suscripcion.fecha_vencimiento
    suscripcion.estado = EstadoSuscripcion.ACTIVA
    suscripcion.plan_nombre = nombre_plan(plan)
    suscripcion.plan_precio_cents = plan.precio_cents
    if desde == hoy:
        suscripcion.fecha_inicio_plan = hoy
    suscripcion.fecha_vencimiento = desde + timedelta(days=plan.duracion_dias)
    suscripcion.plan_id = plan.id
    suscripcion.minutos_voz_mes = plan.minutos_voz_mes
    suscripcion.recordatorio_2d_enviado = False
    suscripcion.recordatorio_1d_enviado = False
    suscripcion.solicitud_contacto_fecha = None
    suscripcion.solicitud_contacto_dispositivos = None

    db.add(PagoSuscripcion(
        suscripcion_id=suscripcion.id,
        monto_cents=plan.precio_cents,
        moneda="PEN",
        culqi_charge_id=charge_id,
        estado="exitoso",
        periodo_inicio=desde,
        periodo_fin=desde + timedelta(days=plan.duracion_dias),
        plan_id=plan.id,
        cuenta_culqi_id=plan.cuenta_culqi_id,
    ))

    r_conf = await db.execute(
        select(ConfiguracionNegocio).where(ConfiguracionNegocio.negocio_id == suscripcion.negocio_id))
    conf = r_conf.scalar_one_or_none()
    if conf:
        conf.max_dispositivos = plan.dispositivos
    else:
        db.add(ConfiguracionNegocio(negocio_id=suscripcion.negocio_id, max_dispositivos=plan.dispositivos))

    # Si el plan nuevo tiene MENOS dispositivos que los conectados, se quedan los más recientes.
    return await dispositivos.ajustar_al_limite(db, suscripcion.negocio_id, plan.dispositivos, token_hash_actual)


async def negocios_superadmin_ids(db: AsyncSession) -> list[UUID]:
    r = await db.execute(select(Usuario.negocio_id).where(Usuario.es_superadmin == True).distinct())  # noqa: E712
    return [row[0] for row in r.all()]


async def notificar_pago(db: AsyncSession, negocio_id, plan) -> None:
    """Aviso en vivo al superadmin (AlertaPagoListener)."""
    negocio = (await db.execute(select(Negocio).where(Negocio.id == negocio_id))).scalar_one_or_none()
    for negocio_id_dev in await negocios_superadmin_ids(db):
        await notificar_negocio(negocio_id_dev, "pago_recibido", {
            "negocio_id": str(negocio_id),
            "negocio_nombre": negocio.nombre if negocio else "-",
            "monto_soles": plan.precio_cents / 100,
            "plan": nombre_plan(plan),
        })
