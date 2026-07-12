"""
Endpoints de suscripción:
- GET /suscripcion/estado → estado actual + días restantes
- GET /suscripcion/limite → puede operar hoy?
- POST /suscripcion/pagar → procesar pago con Culqi
- POST /suscripcion/cancelar
"""
import logging
import httpx
from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.suscripcion import Suscripcion, PagoSuscripcion, OperacionDiaria, EstadoSuscripcion
from app.schemas.suscripcion import (
    SuscripcionResponse, LimiteOperacionResponse,
    PagarSuscripcionRequest, AdminStatsResponse,
    PlanesResponse, PlanDispositivosInfo,
    SolicitarSuscripcionRequest,
)
from app.models.configuracion import ConfiguracionSistema, ConfiguracionNegocio
from app.models.negocio import Negocio
from app.api.v1.deps import get_current_usuario
from app.core.config import settings
from app.services.email_service import enviar_email

# Correo del desarrollador — unico destino de "solicitar-contacto" mientras
# Culqi este pausado. Mismo correo que aparece en soporte/acerca de la app.
_EMAIL_DESARROLLADOR = "info@hameraidata.com"

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/suscripcion", tags=["Suscripción"])

# Placeholders con los que se siembra ConfiguracionSistema si nadie configuró
# claves reales todavía — no son claves válidas, deben tratarse como "vacío".
_CULQI_PLACEHOLDER_PK = "pk_test_..."
_CULQI_PLACEHOLDER_SK = "sk_test_..."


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


@router.get("/planes", response_model=PlanesResponse)
async def obtener_planes(db: AsyncSession = Depends(get_db)):
    """Lista los 4 planes disponibles con precios actuales."""
    r = await db.execute(select(ConfiguracionSistema).where(ConfiguracionSistema.id == 1))
    cfg = r.scalar_one_or_none()

    precios = {
        1:  cfg.plan_1_dispositivo_cents  if cfg else 3990,
        3:  cfg.plan_3_dispositivos_cents if cfg else 9990,
        5:  cfg.plan_5_dispositivos_cents if cfg else 15990,
        10: cfg.plan_10_dispositivos_cents if cfg else 28990,
    }
    # Nombres alineados a los segmentos reales del negocio: bodegas/tiendas
    # familiares (núcleo del mercado), locales con equipo de 3 a 5 personas,
    # y empresas de 10+ dispositivos.
    nombres = {
        1: "Bodega Familiar",
        3: "Local (3 dispositivos)",
        5: "Local (5 dispositivos)",
        10: "Empresa",
    }

    public_key, _ = _resolver_claves_culqi(cfg)

    return PlanesResponse(
        planes=[
            PlanDispositivosInfo(
                dispositivos=d,
                precio_cents=p,
                precio_soles=p / 100,
                nombre=nombres[d],
            )
            for d, p in precios.items()
        ],
        culqi_public_key=public_key,
    )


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

    r2 = await db.execute(select(ConfiguracionSistema).where(ConfiguracionSistema.id == 1))
    cfg = r2.scalar_one_or_none()
    precios = {
        1:  cfg.plan_1_dispositivo_cents  if cfg else 3990,
        3:  cfg.plan_3_dispositivos_cents if cfg else 9990,
        5:  cfg.plan_5_dispositivos_cents if cfg else 15990,
        10: cfg.plan_10_dispositivos_cents if cfg else 28990,
    }
    precio_soles = precios.get(data.dispositivos, precios[1]) / 100

    texto = f"""Nueva solicitud de suscripcion — CaseritoAI

Negocio: {nombre_negocio}
Celular del negocio: {celular_negocio}
Usuario: {current_user.nombre} <{current_user.email}>
Plan de interes: {data.dispositivos} dispositivo(s) — S/{precio_soles:.2f}/mes

Culqi esta pausado — coordinar el alta manualmente con este negocio.
"""
    html = f"""
    <p style="margin:0 0 16px;color:#475569;font-size:15px;line-height:1.6;">Nueva solicitud de suscripción.</p>
    <table style="width:100%;border-collapse:collapse;font-size:14px;color:#0F172A;">
      <tr><td style="padding:6px 0;color:#64748B;">Negocio</td><td style="padding:6px 0;font-weight:600;">{nombre_negocio}</td></tr>
      <tr><td style="padding:6px 0;color:#64748B;">Celular</td><td style="padding:6px 0;">{celular_negocio}</td></tr>
      <tr><td style="padding:6px 0;color:#64748B;">Usuario</td><td style="padding:6px 0;">{current_user.nombre} ({current_user.email})</td></tr>
      <tr><td style="padding:6px 0;color:#64748B;">Plan</td><td style="padding:6px 0;font-weight:600;">{data.dispositivos} dispositivo(s) — S/{precio_soles:.2f}/mes</td></tr>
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
    if suscripcion.estado == EstadoSuscripcion.TRIAL:
        dias_pasados = (date.today() - suscripcion.trial_inicio).days
        dias_trial_restantes = max(0, suscripcion.trial_dias - dias_pasados)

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

    # Trial activo
    dias_pasados = (hoy - suscripcion.trial_inicio).days
    dias_restantes = max(0, suscripcion.trial_dias - dias_pasados)

    if dias_restantes == 0:
        return LimiteOperacionResponse(
            puede_operar=False, es_trial=True, operaciones_hoy=0,
            limite_diario=suscripcion.trial_ops_por_dia,
            operaciones_restantes_hoy=0, dias_trial_restantes=0,
            mensaje=f"Período de prueba finalizado"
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
    # Validar plan solicitado
    planes_validos = {1, 3, 5, 10}
    if data.num_dispositivos not in planes_validos:
        raise HTTPException(status_code=400, detail="Plan inválido. Elige: 1, 3, 5 o 10 dispositivos")

    if not data.culqi_token or not data.culqi_token.strip():
        raise HTTPException(status_code=400, detail="Falta el token de pago")

    result = await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == current_user.negocio_id))
    suscripcion = result.scalar_one_or_none()
    if not suscripcion:
        raise HTTPException(status_code=404, detail="Sin suscripción")

    # Leer precio del plan y claves de Culqi desde BD
    r_cfg = await db.execute(select(ConfiguracionSistema).where(ConfiguracionSistema.id == 1))
    cfg = r_cfg.scalar_one_or_none()
    precios = {
        1:  cfg.plan_1_dispositivo_cents  if cfg else 3990,
        3:  cfg.plan_3_dispositivos_cents if cfg else 9990,
        5:  cfg.plan_5_dispositivos_cents if cfg else 15990,
        10: cfg.plan_10_dispositivos_cents if cfg else 28990,
    }
    nombres = {1: "Bodega Familiar", 3: "Local", 5: "Local", 10: "Empresa"}
    precio_cents = precios[data.num_dispositivos]
    nombre_plan = f"{nombres[data.num_dispositivos]} ({data.num_dispositivos} disp.)"

    _, secret_key = _resolver_claves_culqi(cfg)
    if not secret_key or secret_key == _CULQI_PLACEHOLDER_SK:
        logger.error("Intento de cobro sin clave secreta de Culqi configurada (negocio_id=%s)", current_user.negocio_id)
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
            "dispositivos": data.num_dispositivos,
        },
        "antifraud_details": {
            "email": current_user.email,
            "first_name": first_name,
            "last_name": last_name,
            "country_code": "PE",
        },
    }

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
    suscripcion.estado = EstadoSuscripcion.ACTIVA
    suscripcion.plan_nombre = nombre_plan
    suscripcion.plan_precio_cents = precio_cents
    suscripcion.fecha_inicio_plan = hoy
    suscripcion.fecha_vencimiento = hoy + timedelta(days=30)
    suscripcion.recordatorio_2d_enviado = False
    suscripcion.recordatorio_1d_enviado = False

    pago = PagoSuscripcion(
        suscripcion_id=suscripcion.id,
        monto_cents=precio_cents,
        moneda="PEN",
        culqi_charge_id=charge.get("id"),
        estado="exitoso",
        periodo_inicio=hoy,
        periodo_fin=hoy + timedelta(days=30),
    )
    db.add(pago)

    # Actualizar límite de dispositivos del negocio
    r_conf = await db.execute(
        select(ConfiguracionNegocio).where(ConfiguracionNegocio.negocio_id == current_user.negocio_id)
    )
    conf_negocio = r_conf.scalar_one_or_none()
    if conf_negocio:
        conf_negocio.max_dispositivos = data.num_dispositivos
    else:
        db.add(ConfiguracionNegocio(negocio_id=current_user.negocio_id, max_dispositivos=data.num_dispositivos))

    await db.commit()

    logger.info(
        "Pago exitoso — negocio_id=%s plan=%s charge_id=%s monto_cents=%s",
        current_user.negocio_id, nombre_plan, charge.get("id"), precio_cents,
    )

    return {
        "mensaje": f"Pago exitoso. {nombre_plan} activado por 30 días.",
        "vencimiento": suscripcion.fecha_vencimiento,
        "dispositivos": data.num_dispositivos,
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
    """Stats globales: cuántos negocios, ingresos. Solo para admins."""
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo administradores")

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
