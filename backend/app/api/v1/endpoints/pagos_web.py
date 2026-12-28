"""
[v2.3] Pago del plan FUERA de la app (política de pagos de Google Play).

La página https://caserito.hameraidata.com/pagar?t=<token> (landing estática en
GitHub Pages) usa estos endpoints públicos. El token del enlace es la única
credencial: solo permite ver el estado del plan de ESE negocio y pagarlo.

- GET  /pagos/enlace/{token}          → negocio, estado del plan y planes a la venta
- POST /pagos/enlace/{token}/cobrar   → cobra con Culqi (3DS incluido) y activa el plan
- POST /pagos/solicitar-enlace        → el cliente pide su enlace con su correo (llega por correo)
- POST /pagos/webhook/culqi           → respaldo: Culqi avisa un cargo; se verifica
                                         consultando el cargo a la API de Culqi
"""
import asyncio
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.base import get_db
from app.models.negocio import Negocio
from app.models.plan import CuentaCulqi
from app.models.suscripcion import Suscripcion, EnlacePago
from app.models.usuario import Usuario
from app.schemas.suscripcion import Autenticacion3DS
from app.services import cobro_culqi, enlace_pago, planes_service, sesion_cache

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/pagos", tags=["Pago web"])


def token_webhook() -> str:
    """Clave que Culqi debe enviar en ?k= al webhook. CULQI_WEBHOOK_TOKEN si está definida;
    si no, derivada de SECRET_KEY (no hay que configurar nada). La URL completa la ve el
    superadmin en «Planes, Culqi e IA» → Culqi."""
    if settings.CULQI_WEBHOOK_TOKEN:
        return settings.CULQI_WEBHOOK_TOKEN
    return hmac.new(settings.SECRET_KEY.encode(), b"culqi-webhook-v1", hashlib.sha256).hexdigest()[:40]


def url_webhook(base: str) -> str:
    return f"{base.rstrip('/')}/api/v1/pagos/webhook/culqi?k={token_webhook()}"


def _mascara_email(email: Optional[str]) -> Optional[str]:
    if not email or "@" not in email:
        return None
    usuario, dominio = email.split("@", 1)
    return (usuario[:2] + "•" * max(1, len(usuario) - 2)) + "@" + dominio


async def _admin_del_negocio(db: AsyncSession, negocio_id) -> Optional[Usuario]:
    r = await db.execute(select(Usuario).where(Usuario.negocio_id == negocio_id, Usuario.es_admin == True,  # noqa: E712
                                               Usuario.activo == True).order_by(Usuario.created_at))  # noqa: E712
    return r.scalars().first()


@router.get("/enlace/{token}")
async def ver_enlace(token: str, db: AsyncSession = Depends(get_db)):
    enlace = await enlace_pago.buscar_vigente(db, token)
    negocio = (await db.execute(select(Negocio).where(Negocio.id == enlace.negocio_id))).scalar_one()
    sus = (await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == enlace.negocio_id))).scalar_one_or_none()
    admin = await _admin_del_negocio(db, enlace.negocio_id)
    planes = []
    for p in await planes_service.planes_activos(db):
        pk, sk = planes_service.claves_culqi(p.cuenta_culqi)
        planes.append({
            "id": str(p.id), "nombre": p.nombre, "descripcion": p.descripcion,
            "dispositivos": p.dispositivos, "precio_cents": p.precio_cents, "precio_soles": p.precio_cents / 100,
            "minutos_voz_mes": p.minutos_voz_mes, "duracion_dias": p.duracion_dias, "destacado": p.destacado,
            "culqi_public_key": pk if cobro_culqi.clave_secreta_valida(sk) else "",
        })
    sugerido = None
    if sus is not None:
        sugerido = str(sus.plan_id or sus.solicitud_contacto_plan_id or "") or None
    return {
        "negocio": negocio.nombre,
        "email": _mascara_email(admin.email if admin else None),
        # Culqi (formulario y 3D Secure) exige un correo válido: el del administrador,
        # al mismo al que se envía el comprobante. El enlace es personal de ese negocio.
        "email_cobro": admin.email if admin else None,
        "estado": sus.estado.value if sus else None,
        "plan_actual": sus.plan_nombre if sus else None,
        "vence": sus.fecha_vencimiento.isoformat() if sus and sus.fecha_vencimiento else None,
        "enlace_expira": enlace.expira_en.isoformat(),
        "plan_sugerido_id": sugerido,
        "planes": planes,
    }


class CobrarEnlaceRequest(BaseModel):
    plan_id: UUID
    culqi_token: str = Field(min_length=5, max_length=200)
    device_finger_print_id: Optional[str] = Field(default=None, max_length=100)
    authentication_3DS: Optional[Autenticacion3DS] = None


COBRO_EN_CURSO_MIN = 3


@router.post("/enlace/{token}/cobrar")
async def cobrar_enlace(token: str, data: CobrarEnlaceRequest, db: AsyncSession = Depends(get_db)):
    enlace = await enlace_pago.buscar_vigente(db, token)
    plan = await planes_service.plan_por_id(db, data.plan_id)
    if plan is None or not plan.activo:
        raise HTTPException(status_code=400, detail="Ese plan no existe o ya no está disponible. Elige otro plan.")
    sus = (await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == enlace.negocio_id))).scalar_one_or_none()
    if sus is None:
        raise HTTPException(status_code=404, detail="Este negocio no tiene suscripción.")
    admin = await _admin_del_negocio(db, enlace.negocio_id)
    if admin is None:
        raise HTTPException(status_code=409, detail="Este negocio no tiene un administrador activo. Escríbenos por WhatsApp.")

    # [v2.3] Un solo cobro a la vez por enlace (dos pestañas = dos cobros). El reintento
    # con 3D Secure trae el mismo token de Culqi y sí pasa.
    ahora = datetime.now(timezone.utc)
    bloqueo = (await db.execute(select(EnlacePago).where(EnlacePago.id == enlace.id).with_for_update())).scalar_one()
    if (bloqueo.cobro_en_curso_hasta and bloqueo.cobro_en_curso_hasta > ahora
            and bloqueo.cobro_culqi_token != data.culqi_token):
        raise HTTPException(status_code=409, detail="Ya hay un pago en curso con este enlace. "
                                                    "Espera un momento y revisa si tu plan ya se activó.")
    bloqueo.cobro_en_curso_hasta = ahora + timedelta(minutes=COBRO_EN_CURSO_MIN)
    bloqueo.cobro_culqi_token = data.culqi_token
    enlace_id = enlace.id
    await db.commit()

    try:
        res = await cobro_culqi.crear_cargo(
            plan=plan, negocio_id=enlace.negocio_id, email=admin.email, nombre=admin.nombre,
            culqi_token=data.culqi_token, device_finger_print_id=data.device_finger_print_id,
            authentication_3DS=data.authentication_3DS.model_dump(exclude_none=True) if data.authentication_3DS else None,
            usuario_id=admin.id, metadata_extra={"enlace_id": str(enlace_id), "origen": "web"},
        )
    except HTTPException:
        # No se cobró: se libera el enlace para que pueda intentar de nuevo.
        await db.rollback()
        libre = (await db.execute(select(EnlacePago).where(EnlacePago.id == enlace_id))).scalar_one()
        libre.cobro_en_curso_hasta, libre.cobro_culqi_token = None, None
        await db.commit()
        raise
    if res["requiere_3ds"]:
        return {"requiere_3ds": True, "mensaje": res["mensaje"]}
    charge = res["charge"]

    # El cargo ya se cobró: se registra aunque el enlace se haya usado en paralelo
    # (el dinero entró), pero un mismo cargo nunca activa dos veces.
    enlace = (await db.execute(select(EnlacePago).where(EnlacePago.id == enlace.id).with_for_update())).scalar_one()
    if enlace.usado_en is None:
        enlace.usado_en = datetime.now(timezone.utc)
        enlace.culqi_charge_id = charge.get("id")
    enlace.cobro_en_curso_hasta = None
    cerradas = []
    if not await cobro_culqi.pago_ya_registrado(db, charge.get("id")):
        cerradas = await cobro_culqi.activar_plan(db, suscripcion=sus, plan=plan, charge_id=charge.get("id"))
    await db.commit()
    await sesion_cache.revocar(cerradas)
    logger.info("Pago web exitoso — negocio_id=%s plan=%s charge_id=%s", enlace.negocio_id, plan.nombre, charge.get("id"))
    await cobro_culqi.notificar_pago(db, enlace.negocio_id, plan)
    return {
        "requiere_3ds": False,
        "mensaje": f"Pago exitoso. {cobro_culqi.nombre_plan(plan)} activado por {plan.duracion_dias} días.",
        "vencimiento": sus.fecha_vencimiento.isoformat() if sus.fecha_vencimiento else None,
        "plan": plan.nombre,
    }


class SolicitarEnlaceRequest(BaseModel):
    email: EmailStr


MAX_ENLACES_WEB_POR_HORA = 3
# [v2.3] La respuesta tarda siempre al menos esto, exista o no la cuenta: así no se
# puede saber qué correos están registrados midiendo el tiempo (el envío del correo tarda).
TIEMPO_MINIMO_RESPUESTA = 2.0
_RESPUESTA_GENERICA = ("Si ese correo es de un administrador registrado en CaseritoAI, "
                       "te enviamos el enlace de pago. Revisa tu bandeja de entrada y la carpeta de spam.")


@router.post("/solicitar-enlace")
async def solicitar_enlace(data: SolicitarEnlaceRequest, db: AsyncSession = Depends(get_db)):
    """Autoservicio desde la web: el administrador escribe su correo y el enlace le
    llega A ESE CORREO (así solo el dueño de la cuenta puede usarlo). La respuesta
    es siempre la misma, exista o no la cuenta, para no revelar qué correos están
    registrados. Máximo 3 enlaces por hora por negocio."""
    inicio = time.monotonic()
    try:
        await _solicitar_enlace(data.email.strip().lower(), db)
    except Exception:
        logger.exception("Error al solicitar enlace de pago")
    espera = TIEMPO_MINIMO_RESPUESTA - (time.monotonic() - inicio)
    if espera > 0:
        await asyncio.sleep(espera)
    return {"mensaje": _RESPUESTA_GENERICA}


async def _solicitar_enlace(email: str, db: AsyncSession) -> None:
    from app.services.email_service import enviar_enlace_pago
    usuario = (await db.execute(select(Usuario).where(
        func.lower(Usuario.email) == email, Usuario.es_admin == True, Usuario.activo == True))).scalars().first()  # noqa: E712
    if usuario is None:
        return
    negocio = (await db.execute(select(Negocio).where(Negocio.id == usuario.negocio_id))).scalar_one_or_none()
    if negocio is None or not negocio.activo:
        return
    recientes = (await db.execute(select(func.count()).select_from(EnlacePago).where(
        EnlacePago.negocio_id == negocio.id, EnlacePago.origen == "web",
        EnlacePago.created_at >= datetime.now(timezone.utc) - timedelta(hours=1)))).scalar_one()
    if recientes >= MAX_ENLACES_WEB_POR_HORA:
        logger.warning("Demasiados enlaces web pedidos (negocio_id=%s)", negocio.id)
        return
    _, url, _ = await enlace_pago.crear(db, negocio.id, origen="web")
    await db.commit()
    try:
        await enviar_enlace_pago(usuario.email, usuario.nombre or "", negocio.nombre, url, settings.HORAS_ENLACE_PAGO)
    except Exception:
        logger.exception("No se pudo enviar el enlace de pago (negocio_id=%s)", negocio.id)


async def _consultar_cargo(db: AsyncSession, charge_id: str) -> Optional[dict]:
    """Busca el cargo en cada cuenta Culqi activa (con su clave secreta)."""
    cuentas = (await db.execute(select(CuentaCulqi).where(CuentaCulqi.activa == True))).scalars().all()  # noqa: E712
    claves = []
    for c in cuentas:
        _, sk = planes_service.claves_culqi(c)
        if cobro_culqi.clave_secreta_valida(sk) and sk not in claves:
            claves.append(sk)
    _, sk_general = planes_service.claves_culqi(None)
    if cobro_culqi.clave_secreta_valida(sk_general) and sk_general not in claves:
        claves.append(sk_general)
    async with httpx.AsyncClient(timeout=15.0) as client:
        for sk in claves:
            try:
                r = await client.get(f"{cobro_culqi.CULQI_API}/charges/{charge_id}",
                                     headers={"Authorization": f"Bearer {sk}"})
            except httpx.RequestError:
                logger.warning("Webhook Culqi: error de red consultando %s", charge_id)
                continue
            if r.status_code == 200:
                return r.json()
    return None


@router.post("/webhook/culqi")
async def webhook_culqi(request: Request, db: AsyncSession = Depends(get_db)):
    """Culqi avisa eventos. No se confía en el cuerpo: solo se usa el id del cargo
    y se consulta el cargo a Culqi con nuestra clave. Responde 200 siempre que
    el aviso se procesó (aunque no aplique) para que Culqi no reintente."""
    # [v2.3] Siempre con clave: evita que cualquiera sature el webhook (y nuestras consultas a Culqi).
    if not hmac.compare_digest(request.query_params.get("k") or "", token_webhook()):
        raise HTTPException(status_code=401, detail="No autorizado")
    try:
        cuerpo = await request.json()
    except Exception:
        return {"ok": False, "motivo": "cuerpo inválido"}
    datos = cuerpo.get("data") if isinstance(cuerpo, dict) else None
    if isinstance(datos, str):
        try:
            datos = json.loads(datos)
        except ValueError:
            datos = None
    charge_id = (datos or {}).get("id") if isinstance(datos, dict) else None
    if not charge_id or not str(charge_id).startswith("chr_"):
        return {"ok": True, "motivo": "evento ignorado"}

    if await cobro_culqi.pago_ya_registrado(db, charge_id):
        return {"ok": True, "motivo": "ya registrado"}
    charge = await _consultar_cargo(db, charge_id)
    if not charge or not cobro_culqi.cargo_exitoso(charge):
        logger.warning("Webhook Culqi: cargo %s no encontrado o no exitoso", charge_id)
        return {"ok": True, "motivo": "cargo no exitoso"}

    meta = charge.get("metadata") or {}
    try:
        negocio_id = UUID(str(meta.get("negocio_id")))
        plan_id = UUID(str(meta.get("plan_id")))
    except ValueError:
        logger.warning("Webhook Culqi: cargo %s sin metadata de CaseritoAI", charge_id)
        return {"ok": True, "motivo": "sin metadata"}
    plan = await planes_service.plan_por_id(db, plan_id)
    sus = (await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == negocio_id).with_for_update())).scalar_one_or_none()
    if plan is None or sus is None:
        logger.error("Webhook Culqi: cargo %s con plan/negocio inexistente (negocio=%s plan=%s)", charge_id, negocio_id, plan_id)
        return {"ok": True, "motivo": "plan o negocio inexistente"}
    if int(charge.get("amount") or 0) != plan.precio_cents or (charge.get("currency_code") or "PEN") != "PEN":
        logger.error("Webhook Culqi: monto del cargo %s (%s) no coincide con el plan (%s). Revisar a mano.",
                     charge_id, charge.get("amount"), plan.precio_cents)
        return {"ok": True, "motivo": "monto distinto, revisión manual"}
    if await cobro_culqi.pago_ya_registrado(db, charge_id):   # otra petición lo registró mientras tanto
        return {"ok": True, "motivo": "ya registrado"}

    cerradas = await cobro_culqi.activar_plan(db, suscripcion=sus, plan=plan, charge_id=charge_id)
    if meta.get("enlace_id"):
        try:
            enlace = (await db.execute(select(EnlacePago).where(EnlacePago.id == UUID(str(meta["enlace_id"]))))).scalar_one_or_none()
            if enlace and enlace.usado_en is None:
                enlace.usado_en, enlace.culqi_charge_id = datetime.now(timezone.utc), charge_id
        except ValueError:
            pass
    await db.commit()
    await sesion_cache.revocar(cerradas)
    logger.info("Webhook Culqi: plan activado — negocio_id=%s charge_id=%s", negocio_id, charge_id)
    await cobro_culqi.notificar_pago(db, negocio_id, plan)
    return {"ok": True, "motivo": "plan activado"}
