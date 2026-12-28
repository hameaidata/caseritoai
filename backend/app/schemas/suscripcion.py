from pydantic import BaseModel, Field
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
    # [v2.2] Prueba gratuita: fin, premio por uso y minutos de voz de la prueba
    trial_fin: Optional[date] = None
    premio: Optional[dict] = None
    voz_prueba: Optional[dict] = None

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
    # [v2.1] Planes desde la tabla `planes`
    id: Optional[str] = None
    codigo: Optional[str] = None
    descripcion: Optional[str] = None
    minutos_voz_mes: int = 0
    duracion_dias: int = 30
    destacado: bool = False
    culqi_public_key: Optional[str] = None   # de la cuenta Culqi a la que se cobra este plan


class PlanesResponse(BaseModel):
    planes: list[PlanDispositivosInfo]
    # Clave pública de Culqi — segura de exponer al cliente (equivalente a una
    # "publishable key"). El frontend la necesita para inicializar el checkout.
    culqi_public_key: str


class Autenticacion3DS(BaseModel):
    """[v2.1] Resultado de Culqi3DS (lo devuelve el banco tras validar al titular).

    [APRENDE] Culqi responde HTTP 200 (no 201) cuando el banco exige 3D Secure.
    La app muestra el formulario del banco con la librería Culqi3DS y, si el
    titular se valida, reenvía el MISMO cargo con estos 5 campos.
    """
    eci: str
    xid: Optional[str] = None
    cavv: str
    protocolVersion: str
    directoryServerTransactionId: Optional[str] = None  # solo en 3DS 2.x


class PagarSuscripcionRequest(BaseModel):
    culqi_token: str          # token generado por Culqi.js en el frontend
    # [v2.1] El plan se elige por id (tabla planes). num_dispositivos queda para
    # la app anterior: se usa el plan activo con ese número de dispositivos.
    plan_id: Optional[UUID] = None
    num_dispositivos: int = 1
    # [v2.1] huella del dispositivo (Culqi3DS.generateDevice()): ayuda al
    # antifraude de Culqi y DEBE ser la misma en el 1er cargo y en el reintento 3DS
    device_finger_print_id: Optional[str] = Field(default=None, max_length=100)
    # [v2.1] solo en el reintento, después de que el titular pasó el 3DS
    authentication_3DS: Optional[Autenticacion3DS] = None


class SolicitarSuscripcionRequest(BaseModel):
    # Mientras Culqi esta pausado (ver README_DEPLOY.md / feedback del
    # desarrollador), el "pago" se reemplaza por un correo directo - este
    # payload solo dice que plan le interesa, para que el desarrollador
    # pueda armar el cobro/afiliacion manual y responder ya con esa info.
    dispositivos: int = 1
    plan_id: Optional[UUID] = None  # [v2.1]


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


# ── Panel de desarrollador: negocios individuales ─────────────────────────────

class ConfirmarPagoRequest(BaseModel):
    # Cuantos dispositivos activa el plan (define tambien el precio de
    # catalogo que queda registrado en Suscripcion.plan_precio_cents).
    dispositivos: Optional[int] = None
    plan_id: Optional[UUID] = None  # [v2.1] preferido sobre `dispositivos`
    # Monto REAL depositado (Yape/transferencia) — puede diferir del precio
    # de catalogo si hubo descuento/negociacion. Esto es lo que queda en
    # PagoSuscripcion.monto_cents (lo que de verdad se cobro).
    monto_cents: int
    dias: int = 30


class ActualizarOpenAIKeyNegocioRequest(BaseModel):
    # None o "" quita la clave propia del negocio (vuelve a usar el
    # fallback global de ConfiguracionSistema.openai_api_key).
    openai_api_key: Optional[str] = None


class NegocioAdminItem(BaseModel):
    negocio_id: UUID
    nombre: str
    celular: Optional[str]
    estado: EstadoSuscripcion
    plan_nombre: Optional[str]
    fecha_vencimiento: Optional[date]
    dias_trial_restantes: int
    max_dispositivos: int
    openai_api_key_configurada: bool
    solicitud_pendiente: bool
    solicitud_fecha: Optional[datetime]
    solicitud_dispositivos: Optional[int]
    ultimo_pago_monto_cents: Optional[int]
    ultimo_pago_fecha: Optional[datetime]
    # [v2.1] Identificación fiscal (RUC/RUT/NIT) y lo que le falta completar
    pais: str = "PE"
    ruc: Optional[str] = None
    etiqueta_id: str = "RUC"
    datos_pendientes: list[str] = []
    # [v2.2] Servicio adicional: lectura de boletas/facturas desde foto o PDF
    lectura_documentos_activa: bool = False
    lectura_documentos_cupo: int = 0
    lectura_documentos_usados: int = 0
    lectura_documentos_solicitada: Optional[datetime] = None
    # [v2.2] Panel del superadmin: contacto, ubicación, plan detallado, uso y consumo de IA
    lectura_documentos_solicitante: Optional[str] = None
    lectura_documentos_mensaje: Optional[str] = None
    solicitud_email: Optional[str] = None
    solicitud_plan: Optional[str] = None
    direccion: Optional[str] = None
    creado: Optional[datetime] = None
    admin_nombre: Optional[str] = None
    admin_email: Optional[str] = None
    usuarios: int = 0
    plan: Optional[dict] = None          # nombre, precio_cents, dispositivos, minutos_voz_mes, inicio, vence, renovacion
    prueba: Optional[dict] = None        # inicio, fin, dias, premio_aplicado
    ia: dict = {}                        # mes: llamadas, minutos_voz, tokens_entrada, tokens_salida, costo_usd, costo_global_usd; costo_total_usd
    uso: dict = {}                       # minutos_30d, dias_activos_30d, ultima_actividad, ventas_mes, ventas_mes_total


class LecturaDocumentosRequest(BaseModel):
    activa: bool
    cupo: int = Field(0, ge=0, le=10000)


class IdentificacionNegocioRequest(BaseModel):
    pais: str = "PE"
    ruc: str


class NegociosAdminListResponse(BaseModel):
    negocios: list[NegocioAdminItem]
    resumen: dict = {}                   # [v2.2] totales para el encabezado del panel
