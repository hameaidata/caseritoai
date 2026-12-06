"""
[v2] Endpoints de eliminación de cuenta (política de Google Play).

[APRENDE] Tres caminos, porque Google exige dos (app + web) y el periodo de
gracia necesita un tercero:
  POST /api/v1/cuenta/eliminar               desde la app (con sesión)
  POST /api/v1/cuenta/eliminar-web           desde la página web /eliminar-cuenta
                                             (sin sesión: correo + contraseña)
  POST /api/v1/cuenta/cancelar-eliminacion   el dueño se arrepiente (≤ 30 días)
Siempre se pide la contraseña y escribir ELIMINAR: es una acción destructiva y
no debe poder dispararse por un toque accidental ni con un token robado solo.
Este router NO lleva el bloqueo por plan vencido: un negocio con el plan
vencido también tiene derecho a eliminar su cuenta.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_usuario
from app.core.security import verify_password
from app.db.base import get_db
from app.models.usuario import Usuario
from app.services import cuenta_service

router = APIRouter(prefix="/cuenta", tags=["Cuenta"])

PALABRA_CONFIRMACION = "ELIMINAR"


class EliminarDesdeApp(BaseModel):
    password: str
    confirmacion: str


class CredencialesWeb(BaseModel):
    email: EmailStr
    password: str
    confirmacion: str = PALABRA_CONFIRMACION


def _validar_confirmacion(texto: str) -> None:
    if texto.strip().upper() != PALABRA_CONFIRMACION:
        raise HTTPException(status_code=400, detail=f"Escribe {PALABRA_CONFIRMACION} para confirmar.")


async def _usuario_por_credenciales(db: AsyncSession, email: str, password: str) -> Usuario:
    # Incluye usuarios INACTIVOS: el dueño de un negocio en eliminación está
    # desactivado y aun así debe poder cancelar. Mismo mensaje para "no
    # existe" y "contraseña mala" (no revela qué correos están registrados).
    usuario = (await db.execute(select(Usuario).where(Usuario.email == email))).scalar_one_or_none()
    if not usuario or not verify_password(password, usuario.hashed_password):
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos.")
    return usuario


async def _ejecutar(db: AsyncSession, usuario: Usuario) -> dict:
    try:
        resultado = await cuenta_service.solicitar_eliminacion(db, usuario)
    except cuenta_service.EliminacionNoPermitida as e:
        raise HTTPException(status_code=400, detail=str(e))
    if resultado["alcance"] == "negocio":
        resultado["mensaje"] = (
            f"Tu negocio y todos sus datos se eliminarán definitivamente el "
            f"{resultado['eliminacion_definitiva'][:10]}. Hasta esa fecha puedes cancelarlo "
            f"desde 'Recuperar mi cuenta' en la pantalla de inicio o en la web.")
    else:
        resultado["mensaje"] = "Tu cuenta fue eliminada. Los registros del negocio se conservan para su dueño."
    return resultado


@router.post("/eliminar")
async def eliminar_desde_app(data: EliminarDesdeApp,
                             current_user: Usuario = Depends(get_current_usuario),
                             db: AsyncSession = Depends(get_db)):
    _validar_confirmacion(data.confirmacion)
    if not verify_password(data.password, current_user.hashed_password):
        raise HTTPException(status_code=401, detail="Contraseña incorrecta.")
    return await _ejecutar(db, current_user)


@router.post("/eliminar-web")
async def eliminar_desde_web(data: CredencialesWeb, db: AsyncSession = Depends(get_db)):
    _validar_confirmacion(data.confirmacion)
    usuario = await _usuario_por_credenciales(db, data.email, data.password)
    if not usuario.activo:
        raise HTTPException(status_code=400, detail="Esta cuenta ya está desactivada o en proceso de eliminación.")
    return await _ejecutar(db, usuario)


@router.post("/cancelar-eliminacion")
async def cancelar_eliminacion(data: CredencialesWeb, db: AsyncSession = Depends(get_db)):
    usuario = await _usuario_por_credenciales(db, data.email, data.password)
    try:
        await cuenta_service.cancelar_eliminacion(db, usuario)
    except cuenta_service.EliminacionNoPermitida as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"mensaje": "Eliminación cancelada. Ya puedes iniciar sesión. Reactiva a tus empleados desde Administración."}
