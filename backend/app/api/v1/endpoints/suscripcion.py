"""
Endpoints de suscripción:
- GET /suscripcion/estado → estado actual + días restantes
- GET /suscripcion/limite → puede operar hoy?
- POST /suscripcion/pagar → procesar pago con Culqi
- POST /suscripcion/cancelar
"""
import logging
from typing import Optional

import httpx
from uuid import UUID
from datetime import date, datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.suscripcion import Suscripcion, PagoSuscripcion, OperacionDiaria, EstadoSuscripcion
from app.schemas.suscripcion import (
    IdentificacionNegocioRequest, LecturaDocumentosRequest,
    SuscripcionResponse, LimiteOperacionResponse,
    PagarSuscripcionRequest, AdminStatsResponse,
    PlanesResponse, PlanDispositivosInfo,
    SolicitarSuscripcionRequest,
    ConfirmarPagoRequest, ActualizarOpenAIKeyNegocioRequest,
    NegocioAdminItem, NegociosAdminListResponse,
)
from app.models.configuracion import ConfiguracionSistema, ConfiguracionNegocio
from app.models.negocio import Negocio
from app.api.v1.deps import get_current_usuario
from app.core.config import settings
from app.services.email_service import enviar_email
from app.services import dispositivos, planes_service, sesion_cache
from app.core.security import hash_token
from app.services.realtime_service import notificar_negocio

# Correo del desarrollador — unico destino de "solicitar-contacto" mientras
# Culqi este pausado. Mismo correo que aparece en soporte/acerca de la app.
_EMAIL_DESARROLLADOR = "info@hameraidata.com"

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/suscripcion", tags=["Suscripción"])

# Placeholders con los que se siembra ConfiguracionSistema si nadie configuró
# claves reales todavía — no son claves válidas, deben tratarse como "vacío".
_CULQI_PLACEHOLDER_PK = "pk_test_..."
_CULQI_PLACEHOLDER_SK = "sk_test_..."


def _solo_superadmin(current_user: Usuario):
    # Mismo criterio que admin.py: es_admin es "administrador de SU negocio"
    # (cualquier bodega cliente puede serlo), es_superadmin es el dueño de
    # CaseritoAI. Los datos de esta seccion (ingresos, negocios de otros,
    # claves OpenAI por negocio) nunca deben quedar accesibles para un
    # admin de negocio cliente, aunque lo sea del suyo propio.
    if not current_user.es_superadmin:
        raise HTTPException(status_code=403, detail="No autorizado")


async def _negocios_superadmin_ids(db: AsyncSession) -> list[UUID]:
    """negocio_id de cada cuenta con es_superadmin=True (normalmente una
    sola: la del desarrollador) — para notificarle por WebSocket eventos
    de OTROS negocios (solicitudes de plan, pagos), no del suyo propio."""
    r = await db.execute(select(Usuario.negocio_id).where(Usuario.es_superadmin == True).distinct())
    return [row[0] for row in r.all()]


def _resolver_claves_culqi(cfg: ConfiguracionSistema | None) -> tuple[str, str]:
    """
    Resuelve las claves de Culqi: primero la fila configurable en BD
    (editable desde el panel admin sin redeploy), si está vacía o es el
    placeholder de siembra, cae a las variables de entorno (.env).
    Devuelve (public_key, secret_key).
    """
    public_key = settings.CULQI_PUBLIC_KEY
    secret_key = settings.CULQI_SECRET_KEY
    if cfg:
        if cfg.culqi_public_key and cfg.culqi_public_key != _CULQI_PLACEHOLDER_PK:
            public_key = cfg.culqi_public_key
        if cfg.culqi_secret_key and cfg.culqi_secret_key != _CULQI_PLACEHOLDER_SK:
            secret_key = cfg.culqi_secret_key
    return public_key, secret_key


# [v2] Cuánto tiempo pueden cachear CloudFront y el celular la lista de planes.
# [APRENDE] Es el ÚNICO endpoint público e idéntico para todos los usuarios
# (precios + clave PÚBLICA de Culqi, que está hecha para ir al cliente), así
# que es seguro cachearlo. 5 minutos: un cambio de precio desde el panel de
# admin tarda como máximo eso en verse. `s-maxage` aplica a CloudFront,
# `max-age` al celular.
CACHE_PLANES = "public, max-age=300, s-maxage=300"


@router.get("/planes", response_model=PlanesResponse)
async def obtener_planes(response: Response, db: AsyncSession = Depends(get_db)):
    """[v2.1] Planes activos desde la tabla `planes` (los controla el superadmin)."""
    response.headers["Cache-Control"] = CACHE_PLANES  # [v2]
    planes = await planes_service.planes_activos(db)
    info = []
    for p in planes:
        pk, _ = planes_service.claves_culqi(p.cuenta_culqi)
        info.append(PlanDispositivosInfo(
            id=str(p.id), codigo=p.codigo, nombre=p.nombre, descripcion=p.descripcion,
            dispositivos=p.dispositivos, precio_cents=p.precio_cents, precio_soles=p.precio_cents / 100,
            minutos_voz_mes=p.minutos_voz_mes, duracion_dias=p.duracion_dias, destacado=p.destacado,
            culqi_public_key=pk,
        ))
    # Clave pública general (la app anterior usa una sola): la del primer plan.
    general = info[0].culqi_public_key if info else planes_service.claves_culqi(None)[0]
    return PlanesResponse(planes=info, culqi_public_key=general or "")


async def _plan_elegido(db: AsyncSession, plan_id, dispositivos: Optional[int], solo_activos: bool = True):
    """Plan por id (app nueva) o por número de dispositivos (app anterior)."""
    plan = None
    if plan_id:
        plan = await planes_service.plan_por_id(db, plan_id)
        if plan is not None and solo_activos and not plan.activo:
            plan = None
    elif dispositivos:
        plan = await planes_service.plan_para_dispositivos(db, dispositivos, solo_activos=solo_activos)
    if plan is None:
        raise HTTPException(status_code=400, detail="Ese plan no existe o ya no está disponible. Elige otro plan.")
    return plan


@router.post("/solicitar-contacto", status_code=200)
async def solicitar_contacto_suscripcion(
    data: SolicitarSuscripcionRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Reemplaza el pago con Culqi mientras la afiliacion este pausada (falta
    regularizar Libro de Reclamaciones / T&C publicos — ver feedback del
    desarrollador). En vez de cobrar, le manda un correo directo al
    desarrollador con los datos del negocio y el plan de interes, para
    coordinar el alta manualmente.
    """
    r = await db.execute(select(Negocio).where(Negocio.id == current_user.negocio_id))
    negocio = r.scalar_one_or_none()
    nombre_negocio = negocio.nombre if negocio else "(negocio no encontrado)"
    celular_negocio = negocio.celular if negocio else "-"

    plan_sol = await _plan_elegido(db, data.plan_id, data.dispositivos)  # [v2.1] tabla planes
    precio_soles = plan_sol.precio_cents / 100

    # Deja registro en BD — antes esto solo mandaba un correo y no quedaba
    # nada consultable desde el panel de desarrollador (GET
    # /suscripcion/admin/negocios). No pisa un estado ACTIVA existente, solo
    # anota que hay una solicitud pendiente de confirmar manualmente.
    r_sus = await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == current_user.negocio_id))
    suscripcion = r_sus.scalar_one_or_none()
    if suscripcion:
        suscripcion.solicitud_contacto_fecha = datetime.now(timezone.utc)
        suscripcion.solicitud_contacto_dispositivos = plan_sol.dispositivos
        suscripcion.solicitud_contacto_email = (current_user.email or "")[:200] or None   # [v2.2]
        suscripcion.solicitud_contacto_plan_id = plan_sol.id
        await db.commit()

    # Avisa en tiempo real al desarrollador (dueño de la plataforma), no al
    # negocio que hizo la solicitud — notificar_negocio no distingue de
    # quien es el negocio_id que se le pasa, asi que sirve para esto.
    for negocio_id_dev in await _negocios_superadmin_ids(db):
        await notificar_negocio(negocio_id_dev, "solicitud_plan", {
            "negocio_id": str(current_user.negocio_id),
            "negocio_nombre": nombre_negocio,
            "celular": celular_negocio,
            "usuario": current_user.nombre,
            "dispositivos": plan_sol.dispositivos,
            "precio_soles": precio_soles,
        })

    texto = f"""Nueva solicitud de suscripcion — CaseritoAI

Negocio: {nombre_negocio}
Celular del negocio: {celular_negocio}
Usuario: {current_user.nombre} <{current_user.email}>
Plan de interes: {plan_sol.nombre} — {plan_sol.dispositivos} dispositivo(s) — S/{precio_soles:.2f}

Culqi esta pausado — coordinar el alta manualmente con este negocio.
"""
    html = f"""
    <p style="margin:0 0 16px;color:#475569;font-size:15px;line-height:1.6;">Nueva solicitud de suscripción.</p>
    <table style="width:100%;border-collapse:collapse;font-size:14px;color:#0F172A;">
      <tr><td style="padding:6px 0;color:#64748B;">Negocio</td><td style="padding:6px 0;font-weight:600;">{nombre_negocio}</td></tr>
      <tr><td style="padding:6px 0;color:#64748B;">Celular</td><td style="padding:6px 0;">{celular_negocio}</td></tr>
      <tr><td style="padding:6px 0;color:#64748B;">Usuario</td><td style="padding:6px 0;">{current_user.nombre} ({current_user.email})</td></tr>
      <tr><td style="padding:6px 0;color:#64748B;">Plan</td><td style="padding:6px 0;font-weight:600;">{plan_sol.nombre} — {plan_sol.dispositivos} dispositivo(s) — S/{precio_soles:.2f}</td></tr>
    </table>
    """
    from app.services.email_service import _envoltorio_html
    try:
        await enviar_email(
            _EMAIL_DESARROLLADOR,
            f"Suscripción — {nombre_negocio}",
            _envoltorio_html("Nueva solicitud de suscripción", html),
            texto,
        )
    except Exception:
        logger.exception("Error enviando correo de solicitud de suscripcion")
        # No revienta la request por un fallo de correo — igual queda
        # registrado en logs y el usuario recibe el mismo mensaje (no hay
        # forma de distinguir "no llegó" de "llegó pero lento" desde acá,
        # y de cualquier forma el negocio no queda bloqueado por esto).

    return {"mensaje": "Hemos recibido tu solicitud. Te contactaremos pronto para activar tu plan."}


@router.get("/estado", response_model=SuscripcionResponse)
async def estado_suscripcion(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == current_user.negocio_id))
    suscripcion = result.scalar_one_or_none()
    if not suscripcion:
        raise HTTPException(status_code=404, detail="Sin suscripción")

    dias_trial_restantes = 0
    premio = voz_prueba = trial_fin = None
    if suscripcion.estado == EstadoSuscripcion.TRIAL:
        # [v2.2] si ya cumplió la meta de uso, aquí recibe los días extra
        if await planes_service.revisar_prueba(db, suscripcion):
            suscripcion.estado = EstadoSuscripcion.VENCIDA
        await db.commit()
        dias_pasados = (date.today() - suscripcion.trial_inicio).days
        dias_trial_restantes = max(0, suscripcion.trial_dias - dias_pasados)
        trial_fin = suscripcion.trial_inicio + timedelta(days=suscripcion.trial_dias)
        premio = await planes_service.progreso_premio(db, suscripcion)
        c = await planes_service.cupo_voz(db, current_user.negocio_id)
        voz_prueba = {"incluidos": c.minutos_incluidos, "usados": round(c.minutos_usados, 1),
                      "ilimitada": c.ilimitado, "agotado": c.agotado}

    return SuscripcionResponse(
        id=suscripcion.id,
        estado=suscripcion.estado,
        trial_inicio=suscripcion.trial_inicio,
        trial_dias=suscripcion.trial_dias,
        trial_ops_por_dia=suscripcion.trial_ops_por_dia,
        dias_trial_restantes=dias_trial_restantes,
        plan_nombre=suscripcion.plan_nombre,
        fecha_vencimiento=suscripcion.fecha_vencimiento,
        renovacion_automatica=suscripcion.renovacion_automatica,
        trial_fin=trial_fin, premio=premio, voz_prueba=voz_prueba,
    )


@router.get("/limite", response_model=LimiteOperacionResponse)
async def verificar_limite(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == current_user.negocio_id))
    suscripcion = result.scalar_one_or_none()
    if not suscripcion:
        return LimiteOperacionResponse(
            puede_operar=False, es_trial=False, operaciones_hoy=0,
            limite_diario=0, operaciones_restantes_hoy=0, dias_trial_restantes=0,
            mensaje="Sin suscripción"
        )

    hoy = date.today()
    es_trial = suscripcion.estado == EstadoSuscripcion.TRIAL

    if suscripcion.estado == EstadoSuscripcion.ACTIVA:
        return LimiteOperacionResponse(
            puede_operar=True, es_trial=False, operaciones_hoy=0,
            limite_diario=999999, operaciones_restantes_hoy=999999,
            dias_trial_restantes=0
        )

    if suscripcion.estado in [EstadoSuscripcion.VENCIDA, EstadoSuscripcion.CANCELADA]:
        return LimiteOperacionResponse(
            puede_operar=False, es_trial=es_trial, operaciones_hoy=0,
            limite_diario=0, operaciones_restantes_hoy=0, dias_trial_restantes=0,
            mensaje="Suscripción vencida o cancelada"
        )

    # Trial activo ([v2.2] con el premio de días extra si ya lo ganó)
    await planes_service.revisar_prueba(db, suscripcion, hoy)
    await db.commit()
    dias_pasados = (hoy - suscripcion.trial_inicio).days
    dias_restantes = max(0, suscripcion.trial_dias - dias_pasados)

    if dias_restantes == 0:
        return LimiteOperacionResponse(
            puede_operar=False, es_trial=True, operaciones_hoy=0,
            limite_diario=suscripcion.trial_ops_por_dia,
            operaciones_restantes_hoy=0, dias_trial_restantes=0,
            mensaje=f"Período de prueba finalizado"
        )

    # [v2.1] Prueba con el plan completo: sin tope diario de operaciones.
    if await planes_service.max_dispositivos_trial(db) is not None:
        return LimiteOperacionResponse(
            puede_operar=True, es_trial=True, operaciones_hoy=0,
            limite_diario=999999, operaciones_restantes_hoy=999999,
            dias_trial_restantes=dias_restantes,
            mensaje=f"Período de prueba: {dias_restantes} días restantes",
        )

    result2 = await db.execute(
        select(OperacionDiaria).where(
            OperacionDiaria.negocio_id == current_user.negocio_id,
            OperacionDiaria.fecha == hoy,
        )
    )
    ops_hoy = result2.scalar_one_or_none()
    cantidad_hoy = ops_hoy.cantidad if ops_hoy else 0
    restantes = max(0, suscripcion.trial_ops_por_dia - cantidad_hoy)

    return LimiteOperacionResponse(
        puede_operar=restantes > 0,
        es_trial=True,
        operaciones_hoy=cantidad_hoy,
        limite_diario=suscripcion.trial_ops_por_dia,
        operaciones_restantes_hoy=restantes,
        dias_trial_restantes=dias_restantes,
        mensaje=f"Período de prueba: {dias_restantes} días restantes" if restantes > 0 else "Límite diario alcanzado",
    )


def _extraer_mensaje_error_culqi(response: httpx.Response) -> str:
    """
    Culqi devuelve, en caso de error, un JSON con 'user_message' (ya en
    español, apto para mostrar tal cual) y 'merchant_message' (técnico, solo
    para logs). Si el cuerpo no es JSON válido (ej. error de gateway/proxy),
    devolvemos un mensaje genérico en vez de reventar parseando.
    """
    try:
        body = response.json()
    except ValueError:
        return "No se pudo procesar el pago. Intenta de nuevo en unos minutos."
    return (
        body.get("user_message")
        or body.get("merchant_message")
        or "El banco rechazó el pago. Verifica los datos de tu tarjeta o intenta con otra."
    )


@router.post("/pagar")
async def pagar_suscripcion(
    data: PagarSuscripcionRequest,
    request: Request,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Cobra con Culqi usando el token generado en el frontend (Culqi Checkout
    Custom vía WebView — los datos de tarjeta nunca pasan por nuestro backend
    ni por nuestro código, solo el token de un solo uso que Culqi genera).
    Si el cargo es exitoso, activa la suscripción por 30 días.

    Seguridad:
    - El monto se calcula 100% en el servidor a partir del plan elegido
      (nunca se confía en un monto enviado por el cliente).
    - El token de Culqi es de un solo uso: reintentar con el mismo token tras
      un cobro exitoso falla del lado de Culqi, lo que previene cobros
      duplicados por reintentos de red o doble-tap accidental.
    - La clave secreta de Culqi nunca sale del backend.
    """
    if not data.culqi_token or not data.culqi_token.strip():
        raise HTTPException(status_code=400, detail="Falta el token de pago")

    result = await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == current_user.negocio_id))
    suscripcion = result.scalar_one_or_none()
    if not suscripcion:
        raise HTTPException(status_code=404, detail="Sin suscripción")

    # [v2.1] Precio, días, dispositivos, minutos de voz y cuenta Culqi salen de
    # la tabla `planes`: el monto nunca lo manda el celular.
    plan = await _plan_elegido(db, data.plan_id, data.num_dispositivos)
    precio_cents = plan.precio_cents
    nombre_plan = f"{plan.nombre} ({plan.dispositivos} disp.)"

    _, secret_key = planes_service.claves_culqi(plan.cuenta_culqi)
    if not secret_key or secret_key == _CULQI_PLACEHOLDER_SK or not secret_key.startswith(("sk_test_", "sk_live_")):
        logger.error("Intento de cobro sin clave secreta de Culqi válida (negocio_id=%s, cuenta=%s)",
                     current_user.negocio_id, plan.cuenta_culqi_id)
        raise HTTPException(status_code=503, detail="Los pagos no están disponibles en este momento. Contáctanos por WhatsApp.")

    # Datos best-effort para el motor antifraude de Culqi (reduce denegaciones
    # injustificadas). Ninguno es obligatorio, se envían si están disponibles.
    partes_nombre = (current_user.nombre or "").strip().split(" ", 1)
    first_name = partes_nombre[0] if partes_nombre else None
    last_name = partes_nombre[1] if len(partes_nombre) > 1 else None

    payload = {
        "amount": precio_cents,
        "currency_code": "PEN",
        "email": current_user.email,
        "source_id": data.culqi_token,
        "description": f"CaseritoAI - {nombre_plan}",
        "capture": True,
        "metadata": {
            "negocio_id": str(current_user.negocio_id),
            "usuario_id": str(current_user.id),
            "plan": nombre_plan,
            "plan_id": str(plan.id),
            "dispositivos": plan.dispositivos,
        },
        "antifraud_details": {
            "email": current_user.email,
            "first_name": first_name,
            "last_name": last_name,
            "country_code": "PE",
        },
    }
    # [v2.1] 3D Secure: la huella del dispositivo va en TODOS los intentos (Culqi
    # exige que sea la misma en el reintento) y authentication_3DS solo en el
    # reintento, después de que el titular se validó con su banco.
    if data.device_finger_print_id:
        payload["antifraud_details"]["device_finger_print_id"] = data.device_finger_print_id
    if data.authentication_3DS:
        payload["authentication_3DS"] = data.authentication_3DS.model_dump(exclude_none=True)

    # Cargo con Culqi — con timeout explícito y manejo de errores de red,
    # para no dejar la request colgada indefinidamente ni reventar con un
    # error 500 crudo si Culqi no responde.
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                "https://api.culqi.com/v2/charges",
                headers={
                    "Authorization": f"Bearer {secret_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except httpx.TimeoutException:
        logger.error("Timeout al conectar con Culqi (negocio_id=%s)", current_user.negocio_id)
        raise HTTPException(status_code=504, detail="El pago está tardando demasiado. Intenta de nuevo en unos minutos.")
    except httpx.RequestError as e:
        logger.error("Error de red al conectar con Culqi (negocio_id=%s): %s", current_user.negocio_id, e)
        raise HTTPException(status_code=502, detail="No pudimos conectar con la pasarela de pago. Intenta de nuevo.")

    # [v2.1] HTTP 200 = Culqi NO cobró todavía: el banco exige 3D Secure. Antes
    # esto se trataba como rechazo (402) y fallaba toda tarjeta que pidiera 3DS.
    # Ahora se le pide a la app que muestre la validación del banco (Culqi3DS)
    # y reintente con authentication_3DS. No se activa nada todavía.
    if response.status_code == 200 and not data.authentication_3DS:
        logger.info("Culqi pide 3DS (negocio_id=%s): %s", current_user.negocio_id, response.text[:300])
        return {
            "requiere_3ds": True,
            "mensaje": "Tu banco necesita confirmar que eres tú. Sigue las instrucciones en pantalla.",
        }

    if response.status_code != 201:
        mensaje = _extraer_mensaje_error_culqi(response)
        logger.warning(
            "Cobro rechazado por Culqi (negocio_id=%s, status=%s): %s",
            current_user.negocio_id, response.status_code, response.text[:500],
        )
        raise HTTPException(status_code=402, detail=mensaje)

    charge = response.json()

    # Defensa adicional: un 201 debería implicar éxito, pero verificamos el
    # estado explícito de Culqi antes de activar el plan.
    if charge.get("state") and charge["state"] not in ("Exitosa", "exitosa"):
        logger.warning("Cargo Culqi con state inesperado (negocio_id=%s): %s", current_user.negocio_id, charge.get("state"))
        raise HTTPException(status_code=402, detail=charge.get("user_message") or "El pago no pudo confirmarse. Intenta de nuevo.")

    # Activar suscripción — 30 días exactos desde el día del pago, y se
    # reinician los avisos de vencimiento para que el nuevo ciclo mande los
    # suyos propios (2 días antes / 1 día antes) en vez de saltárselos.
    hoy = date.today()
    # [v2.1] Renovación anticipada: si el plan sigue vigente, los 30 días se suman
    # al vencimiento actual (antes se contaban desde hoy y el cliente perdía los
    # días que le quedaban por pagar antes).
    desde = hoy
    if (suscripcion.estado == EstadoSuscripcion.ACTIVA and suscripcion.fecha_vencimiento
            and suscripcion.fecha_vencimiento > hoy):
        desde = suscripcion.fecha_vencimiento
    suscripcion.estado = EstadoSuscripcion.ACTIVA
    suscripcion.plan_nombre = nombre_plan
    suscripcion.plan_precio_cents = precio_cents
    if desde == hoy:
        suscripcion.fecha_inicio_plan = hoy
    suscripcion.fecha_vencimiento = desde + timedelta(days=plan.duracion_dias)
    suscripcion.plan_id = plan.id
    suscripcion.minutos_voz_mes = plan.minutos_voz_mes
    suscripcion.recordatorio_2d_enviado = False
    suscripcion.recordatorio_1d_enviado = False
    # Ya se pagó — la solicitud manual (si la había) queda resuelta.
    suscripcion.solicitud_contacto_fecha = None
    suscripcion.solicitud_contacto_dispositivos = None

    pago = PagoSuscripcion(
        suscripcion_id=suscripcion.id,
        monto_cents=precio_cents,
        moneda="PEN",
        culqi_charge_id=charge.get("id"),
        estado="exitoso",
        periodo_inicio=desde,
        periodo_fin=desde + timedelta(days=plan.duracion_dias),
        plan_id=plan.id,
        cuenta_culqi_id=plan.cuenta_culqi_id,  # [v2.1] a qué cuenta Culqi entró el dinero
    )
    db.add(pago)

    # Actualizar límite de dispositivos del negocio
    r_conf = await db.execute(
        select(ConfiguracionNegocio).where(ConfiguracionNegocio.negocio_id == current_user.negocio_id)
    )
    conf_negocio = r_conf.scalar_one_or_none()
    if conf_negocio:
        conf_negocio.max_dispositivos = plan.dispositivos
    else:
        db.add(ConfiguracionNegocio(negocio_id=current_user.negocio_id, max_dispositivos=plan.dispositivos))

    # [v2.1] Si el plan nuevo tiene MENOS dispositivos que los conectados, se
    # quedan los más recientes (siempre el que pagó) y el resto se desconecta.
    token_actual = (request.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
    cerradas = await dispositivos.ajustar_al_limite(
        db, current_user.negocio_id, plan.dispositivos, hash_token(token_actual) if token_actual else None)

    await db.commit()
    await sesion_cache.revocar(cerradas)

    logger.info(
        "Pago exitoso — negocio_id=%s plan=%s charge_id=%s monto_cents=%s",
        current_user.negocio_id, nombre_plan, charge.get("id"), precio_cents,
    )

    r_negocio = await db.execute(select(Negocio).where(Negocio.id == current_user.negocio_id))
    negocio_pagador = r_negocio.scalar_one_or_none()
    for negocio_id_dev in await _negocios_superadmin_ids(db):
        await notificar_negocio(negocio_id_dev, "pago_recibido", {
            "negocio_id": str(current_user.negocio_id),
            "negocio_nombre": negocio_pagador.nombre if negocio_pagador else "-",
            "monto_soles": precio_cents / 100,
            "plan": nombre_plan,
        })

    return {
        "requiere_3ds": False,  # [v2.1]
        "mensaje": f"Pago exitoso. {nombre_plan} activado por {plan.duracion_dias} días.",
        "vencimiento": suscripcion.fecha_vencimiento,
        "dispositivos": plan.dispositivos,
        "precio_soles": precio_cents / 100,
    }


@router.post("/cancelar")
async def cancelar_suscripcion(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == current_user.negocio_id))
    suscripcion = result.scalar_one_or_none()
    if not suscripcion:
        raise HTTPException(status_code=404, detail="Sin suscripción")

    suscripcion.renovacion_automatica = False
    await db.commit()
    return {"mensaje": "Renovación automática desactivada. Tu plan sigue activo hasta la fecha de vencimiento."}


# ── Admin endpoints ──────────────────────────────────────────────────────────

@router.get("/admin/stats", response_model=AdminStatsResponse)
async def admin_stats(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Stats globales: cuántos negocios, ingresos de TODA la plataforma.
    Solo para el desarrollador (es_superadmin) — antes chequeaba es_admin,
    lo que dejaba estos agregados de toda la plataforma visibles para
    cualquier admin de negocio cliente (bug de seguridad, corregido).
    """
    _solo_superadmin(current_user)

    from app.models.negocio import Negocio
    r1 = await db.execute(select(func.count()).select_from(Negocio))
    total = r1.scalar()

    r2 = await db.execute(select(func.count()).where(Suscripcion.estado == EstadoSuscripcion.TRIAL))
    trial = r2.scalar()

    r3 = await db.execute(select(func.count()).where(Suscripcion.estado == EstadoSuscripcion.ACTIVA))
    activos = r3.scalar()

    r4 = await db.execute(select(func.count()).where(Suscripcion.estado == EstadoSuscripcion.VENCIDA))
    vencidos = r4.scalar()

    hoy = date.today()
    r5 = await db.execute(
        select(func.sum(PagoSuscripcion.monto_cents)).where(
            func.extract("month", PagoSuscripcion.created_at) == hoy.month,
            func.extract("year", PagoSuscripcion.created_at) == hoy.year,
            PagoSuscripcion.estado == "exitoso",
        )
    )
    ingresos_mes = r5.scalar() or 0

    return AdminStatsResponse(
        total_negocios=total,
        negocios_trial=trial,
        negocios_activos=activos,
        negocios_vencidos=vencidos,
        ingresos_mes_cents=ingresos_mes,
    )


@router.get("/admin/negocios", response_model=NegociosAdminListResponse)
async def listar_negocios_admin(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Panel del superadmin: cada negocio con su plan detallado, contacto del
    administrador, solicitudes (plan y lectura de documentos), consumo de IA del
    mes (con la clave global o la propia) y minutos de uso de la app.
    [v2.2] Todo con consultas agrupadas (no una por negocio).
    """
    _solo_superadmin(current_user)
    from zoneinfo import ZoneInfo
    from app.services.identidad_fiscal import datos_pendientes, etiqueta
    from app.services.compras_ia import usados_mes
    from app.models.configuracion import ActividadDiaria
    from app.models.plan import ConsumoIA, Plan
    from app.models.venta import Venta, EstadoVenta

    lima = ZoneInfo("America/Lima")
    hoy_lima = datetime.now(lima).date()
    inicio_mes = datetime.combine(hoy_lima.replace(day=1), datetime.min.time(), tzinfo=lima)

    filas = (await db.execute(
        select(Negocio, Suscripcion, ConfiguracionNegocio, ConfiguracionSistema)
        .join(Suscripcion, Suscripcion.negocio_id == Negocio.id, isouter=True)
        .join(ConfiguracionNegocio, ConfiguracionNegocio.negocio_id == Negocio.id, isouter=True)
        .join(ConfiguracionSistema, ConfiguracionSistema.id == 1, isouter=True)
        .order_by(Negocio.created_at.desc())
    )).all()

    # Administrador principal (el más antiguo) y número de usuarios activos por negocio
    admins: dict = {}
    usuarios_n: dict = {}
    for u in (await db.execute(select(Usuario).where(Usuario.activo == True)  # noqa: E712
                               .order_by(Usuario.created_at))).scalars().all():
        usuarios_n[u.negocio_id] = usuarios_n.get(u.negocio_id, 0) + 1
        if u.es_admin and u.negocio_id not in admins:
            admins[u.negocio_id] = u
    # Último pago por suscripción
    ultimos: dict = {}
    for p in (await db.execute(select(PagoSuscripcion).order_by(PagoSuscripcion.created_at.desc()))).scalars().all():
        ultimos.setdefault(p.suscripcion_id, p)
    planes = {p.id: p for p in (await db.execute(select(Plan))).scalars().all()}
    # Consumo de IA del mes y total
    ia_mes = {r.negocio_id: r for r in (await db.execute(
        select(ConsumoIA.negocio_id, func.count().label("llamadas"),
               func.coalesce(func.sum(ConsumoIA.segundos_audio), 0).label("seg"),
               func.coalesce(func.sum(ConsumoIA.tokens_entrada), 0).label("tin"),
               func.coalesce(func.sum(ConsumoIA.tokens_salida), 0).label("tout"),
               func.coalesce(func.sum(ConsumoIA.costo_usd), 0).label("costo"),
               func.coalesce(func.sum(ConsumoIA.costo_usd).filter(ConsumoIA.clave_propia == False), 0).label("global_"))  # noqa: E712
        .where(ConsumoIA.created_at >= inicio_mes).group_by(ConsumoIA.negocio_id))).all()}
    ia_hist = {r[0]: r for r in (await db.execute(
        select(ConsumoIA.negocio_id, func.coalesce(func.sum(ConsumoIA.costo_usd), 0),
               func.coalesce(func.sum(ConsumoIA.tokens_entrada), 0), func.coalesce(func.sum(ConsumoIA.tokens_salida), 0))
        .group_by(ConsumoIA.negocio_id))).all()}
    ia_total = {k: float(v[1] or 0) for k, v in ia_hist.items()}
    # Uso de la app (últimos 30 días) y ventas del mes
    uso = {r.negocio_id: r for r in (await db.execute(
        select(ActividadDiaria.negocio_id, func.coalesce(func.sum(ActividadDiaria.minutos), 0).label("minutos"),
               func.count(func.distinct(ActividadDiaria.fecha)).label("dias"),
               func.max(ActividadDiaria.ultimo_ts).label("ultima"))
        .where(ActividadDiaria.fecha >= hoy_lima - timedelta(days=29)).group_by(ActividadDiaria.negocio_id))).all()}
    # Último inicio de sesión (sesiones_usuario.created_at): hay historia desde antes del panel
    from app.models.configuracion import SesionUsuario
    logins = {r[0]: r[1] for r in (await db.execute(
        select(SesionUsuario.negocio_id, func.max(SesionUsuario.created_at)).group_by(SesionUsuario.negocio_id))).all()}
    ultima_venta = {r[0]: r[1] for r in (await db.execute(
        select(Venta.negocio_id, func.max(Venta.created_at)).group_by(Venta.negocio_id))).all()}
    ventas = {r.negocio_id: r for r in (await db.execute(
        select(Venta.negocio_id, func.count().label("n"), func.coalesce(func.sum(Venta.total), 0).label("total"))
        .where(Venta.estado == EstadoVenta.ACTIVA, Venta.created_at >= inicio_mes).group_by(Venta.negocio_id))).all()}

    items: list[NegocioAdminItem] = []
    for negocio, suscripcion, conf_negocio, sistema in filas:
        ultimo_pago = ultimos.get(suscripcion.id) if suscripcion else None
        dias_trial_restantes = 0
        prueba = None
        if suscripcion and suscripcion.estado == EstadoSuscripcion.TRIAL:
            dias_pasados = (date.today() - suscripcion.trial_inicio).days
            dias_trial_restantes = max(0, suscripcion.trial_dias - dias_pasados)
        if suscripcion and suscripcion.trial_inicio:
            prueba = {"inicio": suscripcion.trial_inicio.isoformat(), "dias": suscripcion.trial_dias,
                      "fin": (suscripcion.trial_inicio + timedelta(days=suscripcion.trial_dias or 0)).isoformat(),
                      "premio_aplicado": bool(getattr(suscripcion, "trial_bonus_aplicado", False))}
        max_dispositivos = (
            conf_negocio.max_dispositivos
            if conf_negocio and conf_negocio.max_dispositivos is not None
            else (sistema.max_dispositivos_por_negocio if sistema else 3)
        )
        plan = None
        if suscripcion and (suscripcion.plan_nombre or suscripcion.plan_id):
            pl = planes.get(suscripcion.plan_id) if suscripcion.plan_id else None
            plan = {"nombre": suscripcion.plan_nombre or (pl.nombre if pl else None),
                    "precio_cents": suscripcion.plan_precio_cents if suscripcion.plan_precio_cents is not None else (pl.precio_cents if pl else None),
                    "dispositivos": pl.dispositivos if pl else max_dispositivos,
                    "minutos_voz_mes": suscripcion.minutos_voz_mes if suscripcion.minutos_voz_mes is not None else (pl.minutos_voz_mes if pl else None),
                    "duracion_dias": pl.duracion_dias if pl else None,
                    "inicio": suscripcion.fecha_inicio_plan.isoformat() if suscripcion.fecha_inicio_plan else None,
                    "vence": suscripcion.fecha_vencimiento.isoformat() if suscripcion.fecha_vencimiento else None,
                    "renovacion": bool(suscripcion.renovacion_automatica)}
        sol_plan = None
        if suscripcion and suscripcion.solicitud_contacto_fecha:
            spl = planes.get(getattr(suscripcion, "solicitud_contacto_plan_id", None))
            sol_plan = (f"{spl.nombre} · S/{spl.precio_cents / 100:.2f} · {spl.dispositivos} disp."
                        if spl else f"{suscripcion.solicitud_contacto_dispositivos or '?'} dispositivo(s)")
        m = ia_mes.get(negocio.id)
        ia = {"llamadas": int(m.llamadas) if m else 0, "minutos_voz": round(float(m.seg) / 60, 1) if m else 0,
              "tokens_entrada": int(m.tin) if m else 0, "tokens_salida": int(m.tout) if m else 0,
              "costo_usd": round(float(m.costo), 4) if m else 0, "costo_global_usd": round(float(m.global_), 4) if m else 0,
              "costo_total_usd": round(ia_total.get(negocio.id, 0), 4),
              "tokens_total_entrada": int(ia_hist[negocio.id][2]) if negocio.id in ia_hist else 0,
              "tokens_total_salida": int(ia_hist[negocio.id][3]) if negocio.id in ia_hist else 0}
        a, v = uso.get(negocio.id), ventas.get(negocio.id)
        login = logins.get(negocio.id)
        # Última actividad = lo más reciente entre el uso medido, el último inicio de sesión y la última venta
        marcas = [x for x in (a.ultima if a else None, login, ultima_venta.get(negocio.id)) if x]
        uso_d = {"minutos_30d": int(a.minutos) if a else 0, "dias_activos_30d": int(a.dias) if a else 0,
                 "ultima_actividad": max(marcas).isoformat() if marcas else None,
                 "ultimo_login": login.isoformat() if login else None,
                 "medido_desde": "2026-12-28",
                 "ventas_mes": int(v.n) if v else 0, "ventas_mes_total": round(float(v.total), 2) if v else 0}
        adm = admins.get(negocio.id)

        items.append(NegocioAdminItem(
            negocio_id=negocio.id,
            nombre=negocio.nombre,
            celular=negocio.celular,
            estado=suscripcion.estado if suscripcion else EstadoSuscripcion.TRIAL,
            plan_nombre=suscripcion.plan_nombre if suscripcion else None,
            fecha_vencimiento=suscripcion.fecha_vencimiento if suscripcion else None,
            dias_trial_restantes=dias_trial_restantes,
            max_dispositivos=max_dispositivos,
            openai_api_key_configurada=bool(conf_negocio and conf_negocio.openai_api_key),
            solicitud_pendiente=bool(suscripcion and suscripcion.solicitud_contacto_fecha),
            solicitud_fecha=suscripcion.solicitud_contacto_fecha if suscripcion else None,
            solicitud_dispositivos=suscripcion.solicitud_contacto_dispositivos if suscripcion else None,
            ultimo_pago_monto_cents=ultimo_pago.monto_cents if ultimo_pago else None,
            ultimo_pago_fecha=ultimo_pago.created_at if ultimo_pago else None,
            pais=negocio.pais or "PE",
            ruc=negocio.ruc,
            etiqueta_id=etiqueta(negocio.pais),
            datos_pendientes=datos_pendientes(negocio.ruc, negocio.pais),
            lectura_documentos_activa=bool(conf_negocio and conf_negocio.lectura_documentos_activa),
            lectura_documentos_cupo=int(conf_negocio.lectura_documentos_cupo or 0) if conf_negocio else 0,
            lectura_documentos_usados=(await usados_mes(db, negocio.id)) if conf_negocio and conf_negocio.lectura_documentos_activa else 0,
            lectura_documentos_solicitada=conf_negocio.lectura_documentos_solicitada_at if conf_negocio else None,
            lectura_documentos_solicitante=(conf_negocio.lectura_documentos_solicitante if conf_negocio else None)
                                           or (adm.email if adm and conf_negocio and conf_negocio.lectura_documentos_solicitada_at else None),
            lectura_documentos_mensaje=conf_negocio.lectura_documentos_mensaje if conf_negocio else None,
            solicitud_email=(getattr(suscripcion, "solicitud_contacto_email", None) or (adm.email if adm else None))
                            if suscripcion and suscripcion.solicitud_contacto_fecha else None,
            solicitud_plan=sol_plan,
            direccion=negocio.direccion,
            creado=negocio.created_at,
            admin_nombre=adm.nombre if adm else None,
            admin_email=adm.email if adm else None,
            usuarios=usuarios_n.get(negocio.id, 0),
            plan=plan, prueba=prueba, ia=ia, uso=uso_d,
        ))

    estados = [i.estado for i in items]
    resumen = {
        "total": len(items),
        "prueba": sum(e == EstadoSuscripcion.TRIAL for e in estados),
        "activos": sum(e == EstadoSuscripcion.ACTIVA for e in estados),
        "vencidos": sum(e in (EstadoSuscripcion.VENCIDA, EstadoSuscripcion.CANCELADA) for e in estados),
        "solicitudes": sum(1 for i in items if i.solicitud_pendiente or (i.lectura_documentos_solicitada and not i.lectura_documentos_activa)),
        "ia_costo_mes_usd": round(sum(i.ia.get("costo_usd", 0) for i in items), 4),
        "ia_costo_global_mes_usd": round(sum(i.ia.get("costo_global_usd", 0) for i in items), 4),
        "ia_minutos_voz_mes": round(sum(i.ia.get("minutos_voz", 0) for i in items), 1),
        "ia_tokens_mes": sum(i.ia.get("tokens_entrada", 0) + i.ia.get("tokens_salida", 0) for i in items),
        "ingresos_ultimos_pagos_cents": None,
        "minutos_uso_30d": sum(i.uso.get("minutos_30d", 0) for i in items),
        "activos_7d": sum(1 for i in items if i.uso.get("ultima_actividad")
                          and datetime.fromisoformat(i.uso["ultima_actividad"]) >= datetime.now(timezone.utc) - timedelta(days=7)),
    }
    resumen.pop("ingresos_ultimos_pagos_cents")
    return NegociosAdminListResponse(negocios=items, resumen=resumen)


@router.patch("/admin/negocios/{negocio_id}/lectura-documentos")
async def configurar_lectura_documentos(
    negocio_id: UUID,
    data: LecturaDocumentosRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """[v2.2] Activa o desactiva el servicio adicional de lectura de boletas/facturas
    (foto o PDF con IA) y fija su cupo de documentos al mes."""
    _solo_superadmin(current_user)
    if not (await db.execute(select(Negocio.id).where(Negocio.id == negocio_id))).first():
        raise HTTPException(status_code=404, detail="Negocio no encontrado")
    cfg = (await db.execute(select(ConfiguracionNegocio).where(
        ConfiguracionNegocio.negocio_id == negocio_id))).scalar_one_or_none()
    if cfg is None:
        cfg = ConfiguracionNegocio(negocio_id=negocio_id)
        db.add(cfg)
    if data.activa and data.cupo <= 0:
        raise HTTPException(status_code=422, detail="Indica cuántos documentos al mes incluye el servicio")
    cfg.lectura_documentos_activa, cfg.lectura_documentos_cupo = data.activa, data.cupo
    await db.commit()
    from app.services.compras_ia import estado_servicio
    estado = await estado_servicio(db, negocio_id)
    await notificar_negocio(negocio_id, "servicio_documentos", {"activo": estado.activo, "cupo": estado.cupo_mensual})
    return estado


@router.patch("/admin/negocios/{negocio_id}/identificacion")
async def corregir_identificacion(
    negocio_id: UUID,
    data: IdentificacionNegocioRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """[v2.1] El desarrollador corrige el país y el RUC/RUT/NIT de cualquier
    negocio (datos antiguos o mal escritos). Mismas validaciones que el registro."""
    _solo_superadmin(current_user)
    from sqlalchemy.exc import IntegrityError
    from app.services.identidad_fiscal import asignar_id_fiscal, datos_pendientes, etiqueta
    negocio = (await db.execute(select(Negocio).where(Negocio.id == negocio_id))).scalar_one_or_none()
    if not negocio:
        raise HTTPException(status_code=404, detail="Negocio no encontrado")
    await asignar_id_fiscal(db, negocio, data.pais, data.ruc)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Ese número ya está registrado en otro negocio") from None
    return {"negocio_id": str(negocio.id), "pais": negocio.pais, "ruc": negocio.ruc,
            "etiqueta_id": etiqueta(negocio.pais), "datos_pendientes": datos_pendientes(negocio.ruc, negocio.pais)}


@router.post("/admin/negocios/{negocio_id}/confirmar-pago")
async def confirmar_pago_manual(
    negocio_id: UUID,
    data: ConfirmarPagoRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    El desarrollador confirma que le llegó un depósito manual (Yape/
    transferencia) de un negocio y activa su plan — reemplaza el cobro
    automático de Culqi mientras esté pausado. Registra un PagoSuscripcion
    real (queda en el historial) y limpia la solicitud pendiente.
    """
    _solo_superadmin(current_user)

    if data.monto_cents <= 0:
        raise HTTPException(status_code=400, detail="El monto debe ser mayor a 0")

    r = await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == negocio_id))
    suscripcion = r.scalar_one_or_none()
    if not suscripcion:
        raise HTTPException(status_code=404, detail="Negocio sin suscripción")

    # [v2.1] Plan de la tabla (el superadmin puede activar también un plan oculto).
    plan = await _plan_elegido(db, data.plan_id, data.dispositivos, solo_activos=False)
    nombre_plan = f"{plan.nombre} ({plan.dispositivos} disp.)"

    hoy = date.today()
    suscripcion.estado = EstadoSuscripcion.ACTIVA
    suscripcion.plan_nombre = nombre_plan
    suscripcion.plan_precio_cents = plan.precio_cents
    suscripcion.plan_id = plan.id
    suscripcion.minutos_voz_mes = plan.minutos_voz_mes
    suscripcion.fecha_inicio_plan = hoy
    suscripcion.fecha_vencimiento = hoy + timedelta(days=data.dias)
    suscripcion.recordatorio_2d_enviado = False
    suscripcion.recordatorio_1d_enviado = False
    suscripcion.solicitud_contacto_fecha = None
    suscripcion.solicitud_contacto_dispositivos = None

    db.add(PagoSuscripcion(
        suscripcion_id=suscripcion.id,
        monto_cents=data.monto_cents,
        moneda="PEN",
        culqi_charge_id=None,  # pago manual, no viene de Culqi
        estado="exitoso",
        periodo_inicio=hoy,
        periodo_fin=hoy + timedelta(days=data.dias),
        plan_id=plan.id,
    ))

    r_conf = await db.execute(select(ConfiguracionNegocio).where(ConfiguracionNegocio.negocio_id == negocio_id))
    conf_negocio = r_conf.scalar_one_or_none()
    if conf_negocio:
        conf_negocio.max_dispositivos = plan.dispositivos
    else:
        db.add(ConfiguracionNegocio(negocio_id=negocio_id, max_dispositivos=plan.dispositivos))

    await db.commit()

    logger.info(
        "Pago manual confirmado por superadmin — negocio_id=%s plan=%s monto_cents=%s dias=%s",
        negocio_id, nombre_plan, data.monto_cents, data.dias,
    )

    return {
        "mensaje": f"{nombre_plan} activado por {data.dias} días.",
        "vencimiento": suscripcion.fecha_vencimiento,
    }


@router.patch("/admin/negocios/{negocio_id}/openai-key")
async def actualizar_openai_key_negocio(
    negocio_id: UUID,
    data: ActualizarOpenAIKeyNegocioRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Asigna/quita la clave OpenAI propia de un negocio específico. Solo el
    desarrollador puede hacerlo — el admin del negocio (es_admin) YA NO
    puede tocar esto vía PATCH /negocio/configuracion (ver negocio.py).
    """
    _solo_superadmin(current_user)

    r = await db.execute(select(Negocio).where(Negocio.id == negocio_id))
    if not r.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Negocio no encontrado")

    r_conf = await db.execute(select(ConfiguracionNegocio).where(ConfiguracionNegocio.negocio_id == negocio_id))
    conf = r_conf.scalar_one_or_none()
    if not conf:
        conf = ConfiguracionNegocio(negocio_id=negocio_id)
        db.add(conf)
        await db.flush()

    conf.openai_api_key = (data.openai_api_key or "").strip() or None
    await db.commit()

    return {"negocio_id": str(negocio_id), "openai_api_key_configurada": bool(conf.openai_api_key)}
