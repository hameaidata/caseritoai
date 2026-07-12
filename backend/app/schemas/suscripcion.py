from pydantic import BaseModel
from uuid import UUID
from datetime import date, datetime
from typing import Optional
from app.models.suscripcion import EstadoSuscripcion


class SuscripcionResponse(BaseModel):
    id: UUID
    estado: EstadoSuscripcion
    trial_inicio: date
    trial_dias: int
    trial_ops_por_dia: int
    dias_trial_restantes: int
    plan_nombre: Optional[str]
    fecha_vencimiento: Optional[date]
    renovacion_automatica: bool

    class Config:
        from_attributes = True


class LimiteOperacionResponse(BaseModel):
    puede_operar: bool
    es_trial: bool
    operaciones_hoy: int
    limite_diario: int
    operaciones_restantes_hoy: int
    dias_trial_restantes: int
    mensaje: Optional[str] = None


class PlanDispositivosInfo(BaseModel):
    dispositivos: int
    precio_cents: int
    precio_soles: float
    nombre: str


class PlanesResponse(BaseModel):
    planes: list[PlanDispositivosInfo]
    # Clave pública de Culqi — segura de exponer al cliente (equivalente a una
    # "publishable key"). El frontend la necesita para inicializar el checkout.
    culqi_public_key: str


class PagarSuscripcionRequest(BaseModel):
    culqi_token: str          # token generado por Culqi.js en el frontend
    num_dispositivos: int = 1  # 1, 3, 5 o 10


class SolicitarSuscripcionRequest(BaseModel):
    # Mientras Culqi esta pausado (ver README_DEPLOY.md / feedback del
    # desarrollador), el "pago" se reemplaza por un correo directo - este
    # payload solo dice que plan le interesa, para que el desarrollador
    # pueda armar el cobro/afiliacion manual y responder ya con esa info.
    dispositivos: int = 1


class ConfigurarTrialRequest(BaseModel):
    """Solo admin del sistema puede cambiar esto"""
    trial_dias: int
    trial_ops_por_dia: int


class AdminStatsResponse(BaseModel):
    total_negocios: int
    negocios_trial: int
    negocios_activos: int
    negocios_vencidos: int
    ingresos_mes_cents: int
