"""
Panel de administración del negocio.
Solo accesible para usuarios con es_admin=True.

Endpoints:
  GET  /admin/usuarios           → lista usuarios del negocio + sesiones activas
  POST /admin/usuarios           → crear usuario adicional (empleado)
  PATCH /admin/usuarios/{uid}/password → cambiar contraseña de cualquier usuario
  DELETE /admin/usuarios/{uid}   → desactivar usuario
  GET  /admin/sesiones           → dispositivos conectados al negocio
  DELETE /admin/sesiones/{sid}   → cerrar sesión específica (expulsar dispositivo)

  GET  /admin/sistema             → config global de la plataforma (solo es_superadmin)
  PATCH /admin/sistema            → editar claves de Culqi/OpenAI y precios (solo es_superadmin)
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID
from pydantic import BaseModel
from typing import Optional

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.configuracion import SesionUsuario, ConfiguracionSistema
from app.core.security import get_password_hash, hash_token
from app.api.v1.deps import get_current_usuario
from app.services import sesion_cache, dispositivos

router = APIRouter(prefix="/admin", tags=["Admin"])


def _solo_admin(current_user: Usuario):
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo administradores pueden realizar esta acción")


def _solo_superadmin(current_user: Usuario):
    # A propósito, distinto de _solo_admin: es_admin es "administrador de SU
    # negocio" (cualquier dueño de bodega cliente puede serlo). Esto protege
    # datos de TODA la plataforma (claves de Culqi, fallback de OpenAI,
    # precios de planes) — nunca debe quedar accesible para un cliente,
    # aunque sea admin de su propio negocio.
    if not current_user.es_superadmin:
        raise HTTPException(status_code=403, detail="No autorizado")


# ── Schemas ────────────────────────────────────────────────────────────────────

class CrearUsuarioRequest(BaseModel):
    nombre: str
    email: str
    password: str
    es_admin: bool = False


class CambiarPasswordAdminRequest(BaseModel):
    password_nuevo: str


class UsuarioResponse(BaseModel):
    id: UUID
    nombre: str
    email: str
    es_admin: bool
    activo: bool


class ConfiguracionSistemaResponse(BaseModel):
    culqi_public_key: str
    culqi_secret_key: str
    openai_api_key: str
    trial_days: int
    trial_operations_per_day: int
    max_dispositivos_por_negocio: int
    plan_1_dispositivo_cents: int
    plan_3_dispositivos_cents: int
    plan_5_dispositivos_cents: int
    plan_10_dispositivos_cents: int

    class Config:
        from_attributes = True


class ConfiguracionSistemaUpdate(BaseModel):
    # Todos opcionales — PATCH parcial, solo se tocan los campos que vengan.
    culqi_public_key: Optional[str] = None
    culqi_secret_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    trial_days: Optional[int] = None
    trial_operations_per_day: Optional[int] = None
    max_dispositivos_por_negocio: Optional[int] = None
    plan_1_dispositivo_cents: Optional[int] = None
    plan_3_dispositivos_cents: Optional[int] = None
    plan_5_dispositivos_cents: Optional[int] = None
    plan_10_dispositivos_cents: Optional[int] = None

    class Config:
        from_attributes = True


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/usuarios")
async def listar_usuarios(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Lista todos los usuarios del negocio con sus sesiones activas."""
    _solo_admin(current_user)

    result = await db.execute(
        select(Usuario).where(
            Usuario.negocio_id == current_user.negocio_id,
            Usuario.activo == True,
        ).order_by(Usuario.created_at)
    )
    usuarios = result.scalars().all()

    # Sesiones activas por usuario
    # [v2.1] Solo vigentes y una por dispositivo (antes: incluía vencidas y duplicados).
    todas_sesiones = dispositivos.agrupar_por_dispositivo(
        await dispositivos.sesiones_vigentes(db, current_user.negocio_id))
    await db.commit()

    sesiones_por_usuario: dict[str, list] = {}
    for s in todas_sesiones:
        uid = str(s.usuario_id)
        sesiones_por_usuario.setdefault(uid, [])
        sesiones_por_usuario[uid].append({
            "id": str(s.id),
            "dispositivo": dispositivos.nombre_visible(s),
            "ip_address": None,  # [v2.1] nunca se muestra (privacidad y seguridad)
            "created_at": s.created_at,
            "last_used_at": s.last_used_at,
        })

    return [
        {
            "id": str(u.id),
            "nombre": u.nombre,
            "email": u.email,
            "es_admin": u.es_admin,
            "activo": u.activo,
            "created_at": u.created_at,
            "sesiones_activas": sesiones_por_usuario.get(str(u.id), []),
            "es_yo": u.id == current_user.id,
        }
        for u in usuarios
    ]


@router.post("/usuarios", status_code=201)
async def crear_usuario(
    data: CrearUsuarioRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Crea un nuevo usuario para el negocio (empleado o admin adicional)."""
    _solo_admin(current_user)

    if len(data.password) < 6:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")

    # Email único global
    exist = await db.execute(select(Usuario).where(Usuario.email == data.email))
    if exist.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Ya existe un usuario con ese email")

    nuevo = Usuario(
        negocio_id=current_user.negocio_id,
        nombre=data.nombre,
        email=data.email,
        hashed_password=get_password_hash(data.password),
        es_admin=data.es_admin,
    )
    db.add(nuevo)
    await db.commit()
    await db.refresh(nuevo)
    return {"id": str(nuevo.id), "nombre": nuevo.nombre, "email": nuevo.email, "es_admin": nuevo.es_admin}


@router.patch("/usuarios/{usuario_id}/password", status_code=204)
async def cambiar_password_usuario(
    usuario_id: UUID,
    data: CambiarPasswordAdminRequest,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Admin cambia la contraseña de cualquier usuario del negocio.
    Cierra TODAS las sesiones de ese usuario (no del negocio completo).
    """
    _solo_admin(current_user)

    if len(data.password_nuevo) < 6:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")

    result = await db.execute(
        select(Usuario).where(
            Usuario.id == usuario_id,
            Usuario.negocio_id == current_user.negocio_id,
        )
    )
    usuario = result.scalar_one_or_none()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    usuario.hashed_password = get_password_hash(data.password_nuevo)

    # Cerrar todas las sesiones de ESE usuario
    sesiones = await db.execute(
        select(SesionUsuario).where(
            SesionUsuario.usuario_id == usuario_id,
            SesionUsuario.activo == True,
        )
    )
    revocadas = []
    for s in sesiones.scalars().all():
        s.activo = False
        revocadas.append(s.token_hash)

    await db.commit()
    await sesion_cache.revocar(revocadas)  # [v2] cierre real, no solo en la tabla


@router.delete("/usuarios/{usuario_id}", status_code=204)
async def desactivar_usuario(
    usuario_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Desactiva un usuario (no puede volver a iniciar sesión). No se puede desactivar a uno mismo."""
    _solo_admin(current_user)

    if usuario_id == current_user.id:
        raise HTTPException(status_code=400, detail="No puedes desactivar tu propia cuenta")

    result = await db.execute(
        select(Usuario).where(
            Usuario.id == usuario_id,
            Usuario.negocio_id == current_user.negocio_id,
        )
    )
    usuario = result.scalar_one_or_none()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    usuario.activo = False

    # Cerrar todas sus sesiones
    sesiones = await db.execute(
        select(SesionUsuario).where(
            SesionUsuario.usuario_id == usuario_id,
            SesionUsuario.activo == True,
        )
    )
    revocadas = []
    for s in sesiones.scalars().all():
        s.activo = False
        revocadas.append(s.token_hash)

    await db.commit()
    await sesion_cache.revocar(revocadas)  # [v2] cierre real, no solo en la tabla


@router.get("/sesiones")
async def listar_sesiones_negocio(
    request: Request,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Dispositivos conectados al negocio ahora mismo: UNA fila por teléfono.

    [v2.1] Antes: una fila por sesión (el mismo celular aparecía 3 veces),
    incluía sesiones vencidas y "este dispositivo" marcaba todas las sesiones
    del mismo usuario. Ahora "es_yo" es la sesión del token de esta petición
    (o el mismo teléfono por X-Device-Id).
    """
    _solo_admin(current_user)
    vigentes = await dispositivos.sesiones_vigentes(db, current_user.negocio_id)
    await db.commit()
    filas = dispositivos.agrupar_por_dispositivo(vigentes)
    usuarios = dict((await db.execute(
        select(Usuario.id, Usuario).where(Usuario.negocio_id == current_user.negocio_id))).all())
    token = (request.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
    mi_hash = hash_token(token) if token else None
    mi_dev = dispositivos.device_id(request)
    return [
        {
            "sesion_id": str(s.id),
            "usuario_id": str(s.usuario_id),
            "usuario_nombre": usuarios[s.usuario_id].nombre if s.usuario_id in usuarios else "—",
            "usuario_email": usuarios[s.usuario_id].email if s.usuario_id in usuarios else "—",
            "dispositivo": dispositivos.nombre_visible(s),
            "ip_address": None,  # [v2.1] nunca se muestra (privacidad y seguridad)
            "created_at": s.created_at,
            "last_used_at": s.last_used_at,
            "es_yo": s.token_hash == mi_hash or (mi_dev is not None and s.device_id == mi_dev),
        }
        for s in filas
    ]


@router.get("/dispositivos/resumen")
async def resumen_dispositivos(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """[v2.1] Cupo del plan: cuántos dispositivos permite, cuántos hay en uso y
    el último dispositivo rechazado por estar lleno (sin IP)."""
    _solo_admin(current_user)
    from app.api.v1.endpoints.auth import _get_config, _get_max_dispositivos
    from app.models.configuracion import ConfiguracionNegocio
    maximo = await _get_max_dispositivos(db, current_user.negocio_id, await _get_config(db))
    en_uso = len(dispositivos.agrupar(await dispositivos.sesiones_vigentes(db, current_user.negocio_id)))
    conf = (await db.execute(select(ConfiguracionNegocio)
                             .where(ConfiguracionNegocio.negocio_id == current_user.negocio_id))).scalar_one_or_none()
    await db.commit()
    intento = None
    if conf and conf.intento_bloqueado_at:
        intento = {"fecha": conf.intento_bloqueado_at, "detalle": conf.intento_bloqueado_detalle}
    return {"max_dispositivos": maximo, "en_uso": en_uso, "ultimo_intento_bloqueado": intento}


@router.delete("/sesiones/{sesion_id}", status_code=204)
async def cerrar_sesion(
    sesion_id: UUID,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Expulsa un dispositivo específico (cierra esa sesión)."""
    _solo_admin(current_user)

    result = await db.execute(
        select(SesionUsuario).where(
            SesionUsuario.id == sesion_id,
            SesionUsuario.negocio_id == current_user.negocio_id,
            SesionUsuario.activo == True,
        )
    )
    sesion = result.scalar_one_or_none()
    if not sesion:
        raise HTTPException(status_code=404, detail="Sesión no encontrada")

    # [v2.1] Se expulsa el TELÉFONO: todas sus sesiones (si tiene device_id).
    cerrar = [sesion]
    if sesion.device_id:
        cerrar = list((await db.execute(select(SesionUsuario).where(
            SesionUsuario.negocio_id == current_user.negocio_id, SesionUsuario.activo == True,  # noqa: E712
            SesionUsuario.device_id == sesion.device_id))).scalars().all())
    for s in cerrar:
        s.activo = False
    await db.commit()
    # [v2] "Expulsar dispositivo" ahora sí lo desconecta: en v1 el celular
    # expulsado seguía operando hasta que su token venciera (7 días).
    await sesion_cache.revocar([s.token_hash for s in cerrar])


async def _get_o_crear_config_sistema(db: AsyncSession) -> ConfiguracionSistema:
    result = await db.execute(select(ConfiguracionSistema).where(ConfiguracionSistema.id == 1))
    config = result.scalar_one_or_none()
    if not config:
        config = ConfiguracionSistema(id=1)
        db.add(config)
        await db.flush()
    return config


@router.get("/sistema", response_model=ConfiguracionSistemaResponse)
async def obtener_configuracion_sistema(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Config global de la plataforma: claves de Culqi, fallback de OpenAI,
    trial y precios de planes. Solo para el dueño de CaseritoAI
    (es_superadmin) — nunca para un admin de negocio cliente.
    """
    _solo_superadmin(current_user)
    config = await _get_o_crear_config_sistema(db)
    return _config_enmascarada(config)


def _config_enmascarada(config) -> ConfiguracionSistemaResponse:
    """[v2.1] Las claves secretas nunca vuelven completas a la app (solo inicio y fin)."""
    from app.services.planes_service import enmascarar
    r = ConfiguracionSistemaResponse.model_validate(config)
    r.culqi_secret_key = enmascarar(r.culqi_secret_key)
    r.openai_api_key = enmascarar(r.openai_api_key)
    return r


@router.patch("/sistema", response_model=ConfiguracionSistemaResponse)
async def actualizar_configuracion_sistema(
    data: ConfiguracionSistemaUpdate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """
    Actualiza solo los campos enviados (PATCH parcial) — todo queda en la
    base de datos, sin tocar variables de entorno ni redeploy.
    """
    _solo_superadmin(current_user)
    config = await _get_o_crear_config_sistema(db)

    datos = data.model_dump(exclude_unset=True)
    for campo, valor in datos.items():
        if isinstance(valor, str):
            valor = valor.strip()
            # [v2.1] La app recibe las claves enmascaradas ("sk-proj-…abcd"): si
            # las devuelve sin cambiar, se ignoran en vez de pisar la clave real.
            if "…" in valor:
                continue
        if campo == "culqi_secret_key" and valor and not str(valor).startswith(("sk_test_", "sk_live_")):
            raise HTTPException(status_code=400, detail="La clave secreta de Culqi empieza con sk_test_ o sk_live_. "
                                                        "Revisa que no sea otra clave (por ejemplo la de OpenAI).")
        setattr(config, campo, valor)

    await db.commit()
    await db.refresh(config)
    return _config_enmascarada(config)
