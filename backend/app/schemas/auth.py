from pydantic import BaseModel, EmailStr, model_validator
from uuid import UUID


class NegocioCreate(BaseModel):
    nombre: str
    celular: str
    # [v2.1] Número fiscal obligatorio y único por país (RUC Perú, RUT Chile, NIT
    # Colombia y Bolivia), validado según el país (app/services/identidad_fiscal.py).
    ruc: str
    pais: str = "PE"

    @model_validator(mode="after")
    def _ruc_valido(self):
        # pais: PE (por defecto), CL, BO o CO; ruc: RUC / RUT / NIT según el país
        from app.services.identidad_fiscal import normalizar_pais, validar_id_fiscal
        try:
            self.pais = normalizar_pais(self.pais)
            self.ruc, _ = validar_id_fiscal(self.ruc, self.pais)
        except ValueError as e:
            raise ValueError(str(e)) from None
        return self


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
    # [v2.1] Solo administradores: si el plan está lleno, cerrar el dispositivo
    # conectado hace más tiempo para poder entrar (ver services/dispositivos.py).
    liberar_dispositivo: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    negocio_id: UUID
    usuario_id: UUID
    nombre_negocio: str
    es_admin: bool
    es_superadmin: bool = False
    # Estado de la suscripción del negocio en el momento del login/registro
    # ("TRIAL" | "ACTIVA" | "VENCIDA" | "CANCELADA"). El login ya NO se
    # bloquea si está vencida — la app usa este campo para redirigir directo
    # a la pantalla de suscripción y bloquear el resto de la funcionalidad
    # (ver AuthGuard en frontend/app/_layout.tsx).
    suscripcion_estado: str = "TRIAL"
    # [v2.1] Datos obligatorios que le faltan al negocio (hoy: ["ruc"]). La app
    # le pide completarlos al administrador antes de seguir (completar-datos).
    datos_pendientes: list[str] = []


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
    # Ver TokenResponse.suscripcion_estado — se repite acá porque /auth/me
    # se llama en cada revalidación de sesión (no solo en login), así que es
    # el punto donde la app se entera si el plan venció DURANTE una sesión
    # ya abierta (ver _reanudarConRevalidacion en el frontend).
    suscripcion_estado: str = "TRIAL"
    # [v2.1] Datos obligatorios que le faltan al negocio (hoy: ["ruc"]). La app
    # le pide completarlos al administrador antes de seguir (completar-datos).
    datos_pendientes: list[str] = []

    class Config:
        from_attributes = True


# ── Recuperación de contraseña ─────────────────────────────────────────────

class RecuperarPasswordRequest(BaseModel):
    email: EmailStr


class ConfirmarRecuperacionRequest(BaseModel):
    email: EmailStr
    codigo: str       # 6 dígitos en texto
    password_nuevo: str


class CompletarDatosRequest(BaseModel):
    """[v2.1] Negocios antiguos sin RUC/RUT/NIT: el administrador lo completa."""
    pais: str = "PE"
    ruc: str


class CompletarDatosResponse(BaseModel):
    pais: str
    ruc: str
    etiqueta_id: str
    tipo_contribuyente: str | None = None
    datos_pendientes: list[str] = []
