import hashlib
import hmac
import secrets
from datetime import date, datetime, timezone, timedelta
from fastapi.responses import JSONResponse
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func, select, update

from app.db.base import get_db
from app.core.security import get_password_hash, verify_password, create_access_token, hash_token
from app.core.config import settings
from app.models.negocio import Negocio
from app.models.usuario import Usuario
from app.models.suscripcion import Suscripcion, EstadoSuscripcion
from app.models.configuracion import ConfiguracionSistema, ConfiguracionNegocio, SesionUsuario
from app.models.recuperacion import TokenRecuperacion
from app.schemas.auth import (
    CompletarDatosRequest, CompletarDatosResponse,
    RegisterRequest, LoginRequest, TokenResponse, MeResponse,
    CambiarPasswordRequest, RecuperarPasswordRequest, ConfirmarRecuperacionRequest,
)
from app.api.v1.deps import get_current_usuario
from app.services.email_service import enviar_codigo_recuperacion
from app.services import sesion_cache, cuenta_service, dispositivos

# [v2.1] Límites anti-abuso de la recuperación de contraseña
RECUPERACION_VIGENCIA_MIN = 15      # minutos que vale un código
RECUPERACION_MAX_INTENTOS = 5       # intentos fallidos antes de invalidar el código
RECUPERACION_MAX_CORREOS = 3        # correos por usuario dentro de la ventana de vigencia

router = APIRouter(prefix="/auth", tags=["Auth"])


# [v2] Movido a app.core.security.hash_token (lo usa también deps.py)
_hash_token = hash_token


async def _resolver_estado_suscripcion(negocio_id, db: AsyncSession) -> str:
    """
    Devuelve el estado ACTUAL de la suscripcion de un negocio, transicionando
    a VENCIDA de una vez si corresponde (trial agotado, o plan pago pasado de
    fecha) en vez de esperar al job diario de scheduler_service — mismo
    chequeo defensivo que antes solo vivia en login(), ahora compartido con
    /auth/me para que el estado se refresque tambien cada vez que la app
    revalida sesion al volver de background (ver _reanudarConRevalidacion en
    el frontend), no solo al iniciar sesion.

    Usado para decidir si se bloquea la funcionalidad de la app (ver
    bloquear_si_suscripcion_vencida en middleware/suscripcion.py) - YA NO se
    usa para bloquear el login en si: el pedido explicito del usuario es que
    el login siempre funcione, y sea la app la que redirija a la pantalla de
    suscripcion sin dejar tocar nada mas.
    """
    result = await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == negocio_id))
    suscripcion = result.scalar_one_or_none()
    if not suscripcion:
        return EstadoSuscripcion.TRIAL.value

    hoy = date.today()
    if suscripcion.estado == EstadoSuscripcion.TRIAL:
        from app.services import planes_service
        vencio = await planes_service.revisar_prueba(db, suscripcion, hoy)   # [v2.2] premio de +7 días
        if vencio:
            suscripcion.estado = EstadoSuscripcion.VENCIDA
        await db.commit()
    elif suscripcion.estado == EstadoSuscripcion.ACTIVA and suscripcion.fecha_vencimiento:
        if hoy > suscripcion.fecha_vencimiento:
            suscripcion.estado = EstadoSuscripcion.VENCIDA
            await db.commit()

    return suscripcion.estado.value


async def _get_config(db: AsyncSession) -> ConfiguracionSistema:
    result = await db.execute(select(ConfiguracionSistema).where(ConfiguracionSistema.id == 1))
    config = result.scalar_one_or_none()
    if not config:
        config = ConfiguracionSistema(
            trial_days=settings.TRIAL_DAYS,
            trial_operations_per_day=settings.TRIAL_OPERATIONS_PER_DAY,
            plan_price_cents=settings.PLAN_PRICE_CENTS,
            plan_name=settings.PLAN_NAME,
        )
    return config


async def _get_max_dispositivos(db: AsyncSession, negocio_id, config: ConfiguracionSistema) -> int:
    """Retorna el límite de dispositivos para el negocio (usa override si existe)."""
    result = await db.execute(
        select(ConfiguracionNegocio).where(ConfiguracionNegocio.negocio_id == negocio_id)
    )
    conf_negocio = result.scalar_one_or_none()
    if conf_negocio and conf_negocio.max_dispositivos is not None:
        return conf_negocio.max_dispositivos
    # [v2.1] En prueba gratuita: los dispositivos del plan de prueba (tabla planes).
    from app.services import planes_service
    disp_trial = await planes_service.max_dispositivos_trial(db)
    if disp_trial is not None:
        return disp_trial
    # [v2] `or 3`: si la fila de configuracion_sistema aún no existe, _get_config
    # devuelve un objeto sin guardar y el default de la columna (3) no se aplica
    # (SQLAlchemy lo pone recién al INSERT) → None → TypeError en el registro.
    return config.max_dispositivos_por_negocio or 3


async def _registrar_sesion(
    db: AsyncSession,
    usuario: Usuario,
    token: str,
    config: ConfiguracionSistema,
    request: Request | None = None,
    liberar: bool = False,
):
    """
    Registra la nueva sesión respetando el límite de dispositivos del plan
    (reglas en app/services/dispositivos.py). Lanza
    dispositivos.LimiteDispositivos si es un dispositivo nuevo y el plan está lleno.

    Devuelve (nueva_sesion, hashes_cerrados) para que el llamador, tras el
    commit, cachee la nueva en Redis y revoque las cerradas.
    """
    max_disp = await _get_max_dispositivos(db, usuario.negocio_id, config)
    dev = dispositivos.device_id(request)
    ip = dispositivos.ip_cliente(request)
    cerradas = await dispositivos.reservar_cupo(db, usuario, dev, ip, max_disp, liberar)

    expires_at = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    nueva_sesion = SesionUsuario(
        usuario_id=usuario.id,
        negocio_id=usuario.negocio_id,
        token_hash=_hash_token(token),
        activo=True,
        dispositivo=dispositivos.nombre_dispositivo(request),
        ip_address=ip,
        device_id=dev,
        expires_at=expires_at,
    )
    db.add(nueva_sesion)
    return nueva_sesion, cerradas


async def _sincronizar_cache_login(usuario: Usuario, nueva_sesion, expulsadas: list[str]) -> None:
    """[v2] Tras el commit: revoca en Redis las expulsadas y cachea la nueva."""
    await sesion_cache.revocar(expulsadas)
    await sesion_cache.registrar(nueva_sesion.token_hash, usuario.id, usuario.negocio_id, nueva_sesion.expires_at)


def _ruc_ya_registrado(pais: str) -> str:
    from app.services.identidad_fiscal import etiqueta
    return (f"Ya existe un negocio registrado con ese {etiqueta(pais)}. Si es tuyo, inicia sesión "
            "o usa \"Recuperar mi cuenta\".")


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(data: RegisterRequest, request: Request, db: AsyncSession = Depends(get_db)):
    # Verificar email único
    result = await db.execute(select(Usuario).where(Usuario.email == data.usuario.email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email ya registrado")

    # [v2.1] Un número fiscal = un solo negocio por país (índice único ux_negocios_pais_ruc).
    ya_registrado = _ruc_ya_registrado(data.negocio.pais)
    if (await db.execute(select(Negocio.id).where(Negocio.pais == data.negocio.pais,
                                                  Negocio.ruc == data.negocio.ruc))).first():
        raise HTTPException(status_code=409, detail=ya_registrado)

    config = await _get_config(db)

    # Crear negocio
    negocio = Negocio(nombre=data.negocio.nombre, celular=data.negocio.celular,
                      ruc=data.negocio.ruc, pais=data.negocio.pais)
    db.add(negocio)
    try:
        await db.flush()
    except IntegrityError:  # otro registro con el mismo número ganó la carrera
        await db.rollback()
        raise HTTPException(status_code=409, detail=ya_registrado) from None

    # Crear configuración propia del negocio (el admin la completa después)
    conf_negocio = ConfiguracionNegocio(negocio_id=negocio.id)
    db.add(conf_negocio)

    # Crear usuario admin
    usuario = Usuario(
        negocio_id=negocio.id,
        nombre=data.usuario.nombre,
        email=data.usuario.email,
        hashed_password=get_password_hash(data.usuario.password),
        es_admin=True,
    )
    db.add(usuario)
    await db.flush()

    # Suscripción trial con valores de la BD
    suscripcion = Suscripcion(
        negocio_id=negocio.id,
        estado=EstadoSuscripcion.TRIAL,
        trial_inicio=date.today(),
        trial_dias=config.trial_days,
        trial_ops_por_dia=config.trial_operations_per_day,
    )
    db.add(suscripcion)

    # negocio_id va en el propio JWT (no solo sub=usuario_id) para que el
    # Lambda de WebSocket ($connect) pueda decodificar a qué negocio
    # pertenece la conexión sin tener que consultar la base de datos —
    # ese Lambda se invoca en cada conexión/reconexión de cada
    # dispositivo, así que evitar el roundtrip a Neon ahí importa.
    token = create_access_token({"sub": str(usuario.id), "negocio_id": str(negocio.id)})
    nueva_sesion, expulsadas = await _registrar_sesion(db, usuario, token, config, request)
    await db.commit()
    await _sincronizar_cache_login(usuario, nueva_sesion, expulsadas)  # [v2]

    return TokenResponse(
        access_token=token,
        negocio_id=negocio.id,
        usuario_id=usuario.id,
        nombre_negocio=negocio.nombre,
        es_admin=True,
        suscripcion_estado=EstadoSuscripcion.TRIAL.value,
    )


@router.post("/login", response_model=TokenResponse)
async def login(data: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Usuario).where(Usuario.email == data.email, Usuario.activo == True))
    usuario = result.scalar_one_or_none()

    if not usuario or not verify_password(data.password, usuario.hashed_password):
        # [v2] Si es el dueño de un negocio en periodo de eliminación, decírselo
        # (en vez de un "credenciales incorrectas" que lo confundiría).
        inactivo = (await db.execute(select(Usuario).where(Usuario.email == data.email))).scalar_one_or_none()
        if inactivo and not inactivo.activo and verify_password(data.password, inactivo.hashed_password):
            pendiente = await cuenta_service.negocio_en_eliminacion(db, inactivo.negocio_id)
            if pendiente:
                raise HTTPException(status_code=403, detail=(
                    f"Este negocio se eliminará el {pendiente.eliminacion_programada_para.date().isoformat()}. "
                    "Para recuperarlo usa 'Recuperar mi cuenta'."))
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

    result2 = await db.execute(select(Negocio).where(Negocio.id == usuario.negocio_id))
    negocio = result2.scalar_one()

    # ── Plan vencido: pedido explícito del usuario ───────────────────────────
    # El login SIEMPRE se permite, aunque el plan esté vencido o cancelado -
    # ya no se corta el acceso acá. En vez de eso, se informa el estado
    # actual de la suscripción en la respuesta (suscripcion_estado) para que
    # la app redirija directo a la pantalla de suscripción y bloquee
    # cualquier otra funcionalidad (ver AuthGuard en _layout.tsx y
    # bloquear_si_suscripcion_vencida en middleware/suscripcion.py, que hace
    # lo mismo del lado del backend para cada endpoint de negocio). No se
    # borra ningún dato: los datos del negocio siguen intactos, solo se
    # bloquea el uso hasta que se renueve.
    suscripcion_estado = await _resolver_estado_suscripcion(usuario.negocio_id, db)

    config = await _get_config(db)
    token = create_access_token({"sub": str(usuario.id), "negocio_id": str(negocio.id)})
    try:
        nueva_sesion, expulsadas = await _registrar_sesion(
            db, usuario, token, config, request, liberar=data.liberar_dispositivo)
    except dispositivos.LimiteDispositivos as e:
        # [v2.1] Plan lleno: se rechaza este dispositivo (no se saca a nadie) y
        # se avisa a los administradores. 409 = conflicto con el estado actual.
        await db.commit()  # guarda que se apagaron las sesiones vencidas
        await dispositivos.registrar_intento_bloqueado(
            db, usuario, dispositivos.nombre_dispositivo(request), e)
        return JSONResponse(status_code=409, content=e.respuesta())
    await db.commit()
    await _sincronizar_cache_login(usuario, nueva_sesion, expulsadas)  # [v2]

    return TokenResponse(
        access_token=token,
        negocio_id=negocio.id,
        usuario_id=usuario.id,
        nombre_negocio=negocio.nombre,
        es_admin=usuario.es_admin,
        es_superadmin=usuario.es_superadmin,
        suscripcion_estado=suscripcion_estado,
        datos_pendientes=_pendientes(negocio, usuario),
    )


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Cierra SOLO la sesión del dispositivo actual (el token que viene en la cabecera).
    Los demás dispositivos del mismo usuario siguen conectados.
    """
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.removeprefix("Bearer ").strip()
    if token:
        token_hash = _hash_token(token)
        sesion = await db.execute(
            select(SesionUsuario).where(
                SesionUsuario.token_hash == token_hash,
                SesionUsuario.activo == True,
            )
        )
        sesion_obj = sesion.scalar_one_or_none()
        if sesion_obj:
            sesion_obj.activo = False
            await db.commit()
        await sesion_cache.revocar([token_hash])  # [v2] el token deja de servir YA


@router.get("/sesiones", summary="Ver dispositivos conectados al negocio")
async def mis_sesiones(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Lista todos los dispositivos conectados al negocio (visible para admin)."""
    config = await _get_config(db)
    max_disp = await _get_max_dispositivos(db, current_user.negocio_id, config)

    # [v2.1] Solo sesiones vigentes, una por dispositivo.
    sesiones = dispositivos.agrupar_por_dispositivo(await dispositivos.sesiones_vigentes(db, current_user.negocio_id))
    await db.commit()
    return {
        "max_dispositivos": max_disp,
        "dispositivos_activos": len(sesiones),
        "sesiones": [
            {
                "id": str(s.id),
                "usuario_id": str(s.usuario_id),
                "dispositivo": dispositivos.nombre_visible(s),
                "ip_address": None,  # [v2.1] nunca se expone (privacidad)
                "created_at": s.created_at,
                "expires_at": s.expires_at,
                "last_used_at": s.last_used_at,
            }
            for s in sesiones
        ],
    }


@router.patch("/cambiar-password", status_code=204)
async def cambiar_password(
    data: CambiarPasswordRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Cambia la contraseña del usuario y cierra TODAS las sesiones del negocio.
    Cualquier dispositivo conectado deberá volver a iniciar sesión.
    """
    if not verify_password(data.password_actual, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="La contraseña actual es incorrecta")

    if len(data.password_nuevo) < 6:
        raise HTTPException(status_code=400, detail="La nueva contraseña debe tener al menos 6 caracteres")

    # Actualizar contraseña
    current_user.hashed_password = get_password_hash(data.password_nuevo)

    # Cerrar TODAS las sesiones del negocio (todos los dispositivos)
    sesiones = await db.execute(
        select(SesionUsuario).where(
            SesionUsuario.negocio_id == current_user.negocio_id,
            SesionUsuario.activo == True,
        )
    )
    revocadas = []
    for sesion in sesiones.scalars().all():
        sesion.activo = False
        revocadas.append(sesion.token_hash)

    await db.commit()
    await sesion_cache.revocar(revocadas)  # [v2]


@router.post("/recuperar-password", status_code=200)
async def recuperar_password(
    data: RecuperarPasswordRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Paso 1: El admin solicita recuperación con su email.

    SIEMPRE responde con el mismo mensaje genérico para no revelar
    si el email existe o si el usuario es admin.
    Esto evita enumeración de usuarios.
    """
    MSG_GENERICO = {"message": "Si el correo corresponde a un administrador activo, recibirás un código en tu bandeja."}

    # Buscar usuario por email
    result = await db.execute(
        select(Usuario).where(Usuario.email == data.email)
    )
    usuario = result.scalar_one_or_none()

    # Validaciones silenciosas (no revelamos el motivo)
    if not usuario:
        return MSG_GENERICO
    if not usuario.es_admin:
        return MSG_GENERICO
    if not usuario.activo:
        return MSG_GENERICO

    ahora = datetime.now(timezone.utc)

    # [v2.1] Tope de correos: evita inundar la bandeja de alguien (y gastar la
    # cuota de Gmail). Responde igual, para no revelar nada.
    recientes = (await db.execute(
        select(func.count(TokenRecuperacion.id)).where(
            TokenRecuperacion.usuario_id == usuario.id,
            TokenRecuperacion.created_at > ahora - timedelta(minutes=RECUPERACION_VIGENCIA_MIN),
        )
    )).scalar_one()
    if recientes >= RECUPERACION_MAX_CORREOS:
        return MSG_GENERICO

    # [v2.1] Solo vale el último código: se invalidan los anteriores pendientes
    await db.execute(
        update(TokenRecuperacion)
        .where(TokenRecuperacion.usuario_id == usuario.id, TokenRecuperacion.usado == False)
        .values(usado=True)
    )

    # Generar código de 6 dígitos
    # [v2.1] `secrets` (criptográficamente seguro) en vez de `random`, que es predecible
    codigo = f"{secrets.randbelow(1_000_000):06d}"
    codigo_hash = hashlib.sha256(codigo.encode()).hexdigest()

    expires_at = ahora + timedelta(minutes=RECUPERACION_VIGENCIA_MIN)

    token = TokenRecuperacion(
        usuario_id=usuario.id,
        negocio_id=usuario.negocio_id,
        codigo_hash=codigo_hash,
        expires_at=expires_at,
    )
    db.add(token)
    await db.commit()

    # Enviar email con código (no bloqueante — usa thread pool)
    try:
        await enviar_codigo_recuperacion(
            to_email=usuario.email,
            nombre=usuario.nombre,
            codigo=codigo,
        )
    except Exception:
        # Nunca fallar la request por error SMTP
        import logging
        logging.getLogger("auth").exception("Error enviando email de recuperación")

    return MSG_GENERICO


@router.post("/confirmar-recuperacion", status_code=200)
async def confirmar_recuperacion(
    data: ConfirmarRecuperacionRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Paso 2: El admin ingresa el código de 6 dígitos + nueva contraseña.

    Validaciones:
    - El email debe existir y ser admin activo
    - El código debe ser el más reciente no-usado y no-vencido para ese usuario
    - La nueva contraseña debe tener al menos 6 caracteres
    - Al confirmar: contraseña actualizada + token marcado como usado + TODAS las sesiones cerradas
    """
    ERROR_INVALIDO = HTTPException(status_code=400, detail="Código inválido o expirado")

    if len(data.password_nuevo) < 6:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")

    # Buscar usuario
    result = await db.execute(
        select(Usuario).where(Usuario.email == data.email)
    )
    usuario = result.scalar_one_or_none()

    if not usuario or not usuario.es_admin or not usuario.activo:
        raise ERROR_INVALIDO

    # [v2.1] Se busca el código VIGENTE del usuario (el último no usado y no
    # vencido) SIN filtrar por el código ingresado: así cada intento fallido se
    # puede contar contra ese código y bloquearlo tras 5 errores.
    codigo_hash = hashlib.sha256(data.codigo.strip().encode()).hexdigest()
    ahora = datetime.now(timezone.utc)

    result_token = await db.execute(
        select(TokenRecuperacion)
        .where(
            TokenRecuperacion.usuario_id == usuario.id,
            TokenRecuperacion.usado == False,
            TokenRecuperacion.expires_at > ahora,
        )
        .order_by(TokenRecuperacion.created_at.desc())
        .limit(1)
        .with_for_update()  # dos intentos simultáneos no pueden contar como uno
    )
    token_rec = result_token.scalar_one_or_none()

    if not token_rec:
        raise ERROR_INVALIDO

    # compare_digest: comparación en tiempo constante (no filtra pistas por timing)
    if not hmac.compare_digest(token_rec.codigo_hash, codigo_hash):
        intentos = (token_rec.intentos or 0) + 1
        await db.execute(
            update(TokenRecuperacion)
            .where(TokenRecuperacion.id == token_rec.id)
            .values(intentos=intentos, usado=intentos >= RECUPERACION_MAX_INTENTOS)
        )
        await db.commit()
        if intentos >= RECUPERACION_MAX_INTENTOS:
            raise HTTPException(status_code=400, detail="Demasiados intentos. Solicita un código nuevo.")
        raise ERROR_INVALIDO

    nuevo_hash = get_password_hash(data.password_nuevo)

    # UPDATE explícito — más confiable en SQLAlchemy async que modificar el objeto
    await db.execute(
        update(Usuario)
        .where(Usuario.id == usuario.id)
        .values(hashed_password=nuevo_hash)
    )

    # Marcar token como usado
    await db.execute(
        update(TokenRecuperacion)
        .where(TokenRecuperacion.id == token_rec.id)
        .values(usado=True)
    )

    # Cerrar TODAS las sesiones activas del usuario
    # [v2] Se leen los hashes antes del UPDATE para revocarlos también en Redis
    hashes_rev = (await db.execute(
        select(SesionUsuario.token_hash).where(
            SesionUsuario.usuario_id == usuario.id,
            SesionUsuario.activo == True,
        )
    )).scalars().all()
    await db.execute(
        update(SesionUsuario)
        .where(
            SesionUsuario.usuario_id == usuario.id,
            SesionUsuario.activo == True,
        )
        .values(activo=False)
    )

    await db.commit()
    await sesion_cache.revocar(hashes_rev)  # [v2]
    return {"message": "Contraseña actualizada correctamente. Inicia sesión con tu nueva contraseña."}


@router.get("/me", response_model=MeResponse)
async def me(current_user: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Negocio).where(Negocio.id == current_user.negocio_id))
    negocio = result.scalar_one()
    suscripcion_estado = await _resolver_estado_suscripcion(current_user.negocio_id, db)
    return MeResponse(
        usuario_id=current_user.id,
        negocio_id=current_user.negocio_id,
        nombre=current_user.nombre,
        email=current_user.email,
        nombre_negocio=negocio.nombre,
        es_admin=current_user.es_admin,
        es_superadmin=current_user.es_superadmin,
        suscripcion_estado=suscripcion_estado,
        datos_pendientes=_pendientes(negocio, current_user),
    )


def _pendientes(negocio: Negocio, usuario: Usuario) -> list[str]:
    # La cuenta del dueño de la plataforma (superadmin) nunca queda frenada.
    from app.services.identidad_fiscal import datos_pendientes
    return [] if usuario.es_superadmin else datos_pendientes(negocio.ruc, negocio.pais)


@router.patch("/completar-datos", response_model=CompletarDatosResponse)
async def completar_datos(data: CompletarDatosRequest, current_user: Usuario = Depends(get_current_usuario),
                          db: AsyncSession = Depends(get_db)):
    """[v2.1] Negocios registrados antes de que el RUC/RUT/NIT fuera obligatorio
    (o con uno mal escrito): el administrador del negocio lo completa una vez.
    Vive en auth.router para funcionar aunque el plan esté vencido. Si el
    negocio ya tiene un número válido, se cambia en Datos fiscales."""
    from app.services.identidad_fiscal import asignar_id_fiscal, datos_pendientes, etiqueta, tipo_contribuyente
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador del negocio puede completar estos datos")
    negocio = (await db.execute(select(Negocio).where(Negocio.id == current_user.negocio_id))).scalar_one()
    if not datos_pendientes(negocio.ruc, negocio.pais):
        raise HTTPException(status_code=409, detail="Tu negocio ya tiene sus datos completos. Puedes cambiarlos en Datos fiscales.")
    await asignar_id_fiscal(db, negocio, data.pais, data.ruc)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Ese número ya está registrado en otro negocio de CaseritoAI") from None
    return CompletarDatosResponse(pais=negocio.pais, ruc=negocio.ruc, etiqueta_id=etiqueta(negocio.pais),
                                  tipo_contribuyente=tipo_contribuyente(negocio.ruc, negocio.pais),
                                  datos_pendientes=datos_pendientes(negocio.ruc, negocio.pais))
