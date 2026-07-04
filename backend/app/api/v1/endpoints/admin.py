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
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID
from pydantic import BaseModel
from typing import Optional

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.configuracion import SesionUsuario
from app.core.security import get_password_hash, verify_password
from app.api.v1.deps import get_current_usuario

router = APIRouter(prefix="/admin", tags=["Admin"])


def _solo_admin(current_user: Usuario):
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo administradores pueden realizar esta acción")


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
    sesiones_result = await db.execute(
        select(SesionUsuario).where(
            SesionUsuario.negocio_id == current_user.negocio_id,
            SesionUsuario.activo == True,
        )
    )
    todas_sesiones = sesiones_result.scalars().all()

    sesiones_por_usuario: dict[str, list] = {}
    for s in todas_sesiones:
        uid = str(s.usuario_id)
        sesiones_por_usuario.setdefault(uid, [])
        sesiones_por_usuario[uid].append({
            "id": str(s.id),
            "dispositivo": s.dispositivo,
            "ip_address": s.ip_address,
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
    for s in sesiones.scalars().all():
        s.activo = False

    await db.commit()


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
    for s in sesiones.scalars().all():
        s.activo = False

    await db.commit()


@router.get("/sesiones")
async def listar_sesiones_negocio(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Lista todos los dispositivos conectados al negocio ahora mismo."""
    _solo_admin(current_user)

    result = await db.execute(
        select(SesionUsuario, Usuario)
        .join(Usuario, Usuario.id == SesionUsuario.usuario_id)
        .where(
            SesionUsuario.negocio_id == current_user.negocio_id,
            SesionUsuario.activo == True,
        )
        .order_by(SesionUsuario.last_used_at.desc())
    )
    rows = result.all()

    return [
        {
            "sesion_id": str(s.id),
            "usuario_id": str(s.usuario_id),
            "usuario_nombre": u.nombre,
            "usuario_email": u.email,
            "dispositivo": s.dispositivo,
            "ip_address": s.ip_address,
            "created_at": s.created_at,
            "last_used_at": s.last_used_at,
            "es_yo": s.usuario_id == current_user.id,
        }
        for s, u in rows
    ]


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

    sesion.activo = False
    await db.commit()
