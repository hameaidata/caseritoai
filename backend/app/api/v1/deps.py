# [APRENDE] "Dependencias" de FastAPI: funciones que se ejecutan ANTES de cada
# endpoint que las pide con Depends(...). get_current_usuario es la puerta de
# seguridad: lee el JWT del header Authorization, verifica la firma, la
# sesión (v2) y el usuario, y entrega el usuario al endpoint.
# JWT = token firmado con SECRET_KEY: el servidor puede comprobar que lo emitió
# él sin guardarlo, pero por eso mismo, para "revocarlo" hace falta una lista
# de sesiones (sesiones_usuario + Redis).
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config import settings
from app.core.security import decode_token, hash_token
from app.db.base import get_db
from app.models.configuracion import SesionUsuario
from app.models.usuario import Usuario
from app.services import sesion_cache

bearer_scheme = HTTPBearer()

MSG_SESION_CERRADA = "Tu sesión se cerró (en este u otro dispositivo). Inicia sesión nuevamente."


async def _sesion_vigente(db: AsyncSession, token_hash: str, user_id: str) -> bool:
    """
    [v2] Verifica que la sesión del token siga activa. Antes no se verificaba
    (ver app/services/sesion_cache.py). Redis primero; Postgres manda.
    """
    estado = await sesion_cache.estado(token_hash, user_id)
    if estado == sesion_cache.ACTIVA:
        return True
    if estado == sesion_cache.REVOCADA:
        return False

    # Redis no la conoce (TTL vencido / recién desplegado) o no responde
    result = await db.execute(
        select(SesionUsuario.usuario_id, SesionUsuario.negocio_id, SesionUsuario.expires_at).where(
            SesionUsuario.token_hash == token_hash,
            SesionUsuario.activo == True,
        )
    )
    fila = result.first()
    if not fila or str(fila.usuario_id) != str(user_id):
        return False
    expira = fila.expires_at
    if expira is not None:
        if expira.tzinfo is None:
            expira = expira.replace(tzinfo=timezone.utc)
        if expira <= datetime.now(timezone.utc):
            return False

    if estado == sesion_cache.DESCONOCIDA:  # Redis responde: re-calentar
        await sesion_cache.registrar(token_hash, fila.usuario_id, fila.negocio_id, fila.expires_at)
    return True


async def get_current_usuario(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Usuario:
    token = credentials.credentials
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido")

    user_id = payload.get("sub")

    # [v2] Logout, cambio de contraseña, límite de dispositivos y "cerrar
    # sesiones" del admin ahora sí invalidan el token.
    if settings.VALIDAR_SESIONES and not await _sesion_vigente(db, hash_token(token), user_id):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_SESION_CERRADA)

    result = await db.execute(select(Usuario).where(Usuario.id == user_id, Usuario.activo == True))
    usuario = result.scalar_one_or_none()

    if not usuario:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario no encontrado")

    # [v2.2] Tiempo de uso para las estadísticas (como máximo 1 escritura por minuto).
    # Se anota para todos, también el superadmin (su negocio también aparece en el panel).
    from app.services import actividad
    await actividad.anotar(usuario.id, usuario.negocio_id)
    return usuario
