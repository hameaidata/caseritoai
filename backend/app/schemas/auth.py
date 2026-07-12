from pydantic import BaseModel, EmailStr
from uuid import UUID


class NegocioCreate(BaseModel):
    nombre: str
    celular: str


class UsuarioCreate(BaseModel):
    nombre: str
    email: EmailStr
    password: str


class RegisterRequest(BaseModel):
    negocio: NegocioCreate
    usuario: UsuarioCreate


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    negocio_id: UUID
    usuario_id: UUID
    nombre_negocio: str
    es_admin: bool
    es_superadmin: bool = False


class CambiarPasswordRequest(BaseModel):
    password_actual: str
    password_nuevo: str


class MeResponse(BaseModel):
    usuario_id: UUID
    negocio_id: UUID
    nombre: str
    email: str
    nombre_negocio: str
    es_admin: bool
    es_superadmin: bool = False

    class Config:
        from_attributes = True


# ── Recuperación de contraseña ─────────────────────────────────────────────

class RecuperarPasswordRequest(BaseModel):
    email: EmailStr


class ConfirmarRecuperacionRequest(BaseModel):
    email: EmailStr
    codigo: str       # 6 dígitos en texto
    password_nuevo: str
