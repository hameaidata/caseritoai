import uuid
from datetime import datetime, date
from enum import Enum as PyEnum
from sqlalchemy import String, DateTime, Boolean, ForeignKey, Integer, Date, Enum, Numeric, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


class EstadoSuscripcion(str, PyEnum):
    TRIAL = "TRIAL"
    ACTIVA = "ACTIVA"
    VENCIDA = "VENCIDA"
    CANCELADA = "CANCELADA"


class Suscripcion(Base):
    __tablename__ = "suscripciones"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), unique=True)

    estado: Mapped[EstadoSuscripcion] = mapped_column(
        Enum(EstadoSuscripcion), default=EstadoSuscripcion.TRIAL
    )

    # Trial
    trial_inicio: Mapped[date] = mapped_column(Date, default=date.today)
    trial_dias: Mapped[int] = mapped_column(Integer, default=7)
    # [v2.2] +N días de premio ya dados por usar la app en la prueba (una sola vez)
    trial_bonus_aplicado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    trial_ops_por_dia: Mapped[int] = mapped_column(Integer, default=10)

    # Plan pago
    plan_nombre: Mapped[str] = mapped_column(String(100), nullable=True)
    plan_precio_cents: Mapped[int] = mapped_column(Integer, nullable=True)
    fecha_inicio_plan: Mapped[date] = mapped_column(Date, nullable=True)
    fecha_vencimiento: Mapped[date] = mapped_column(Date, nullable=True)
    renovacion_automatica: Mapped[bool] = mapped_column(Boolean, default=True)
    # [v2.1] Plan contratado y los minutos de voz que incluía AL PAGAR (si el
    # superadmin cambia el plan después, este ciclo conserva lo que se pagó).
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("planes.id"), nullable=True)
    minutos_voz_mes: Mapped[int] = mapped_column(Integer, nullable=True)

    # Avisos de vencimiento — evitan reenviar el mismo correo si el job
    # diario corre más de una vez el mismo día. Se reinician a False cada
    # vez que se paga/renueva el plan (nueva fecha_vencimiento → nuevo ciclo
    # de avisos).
    recordatorio_2d_enviado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    recordatorio_1d_enviado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))

    # Culqi
    culqi_customer_id: Mapped[str] = mapped_column(String(100), nullable=True)
    culqi_subscription_id: Mapped[str] = mapped_column(String(100), nullable=True)

    # Solicitud de contacto (pago manual mientras Culqi esta pausado) — se
    # llena en POST /suscripcion/solicitar-contacto y se limpia cuando el
    # desarrollador confirma el pago manualmente desde el panel. Permite
    # mostrar "pendiente hace X dias" en vez de depender solo del correo.
    solicitud_contacto_fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    solicitud_contacto_dispositivos: Mapped[int] = mapped_column(Integer, nullable=True)
    # [v2.2] Quién pidió el plan y cuál (para responderle desde el panel del superadmin). Migración 0025.
    solicitud_contacto_email: Mapped[str] = mapped_column(String(200), nullable=True)
    solicitud_contacto_plan_id: Mapped[uuid.UUID] = mapped_column(nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    negocio: Mapped["Negocio"] = relationship("Negocio", back_populates="suscripcion")
    pagos: Mapped[list["PagoSuscripcion"]] = relationship("PagoSuscripcion", back_populates="suscripcion")


class PagoSuscripcion(Base):
    __tablename__ = "pagos_suscripcion"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    suscripcion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("suscripciones.id"))
    monto_cents: Mapped[int] = mapped_column(Integer)
    moneda: Mapped[str] = mapped_column(String(3), default="PEN")
    culqi_charge_id: Mapped[str] = mapped_column(String(100), nullable=True)
    estado: Mapped[str] = mapped_column(String(50), default="exitoso")
    periodo_inicio: Mapped[date] = mapped_column(Date, nullable=True)
    periodo_fin: Mapped[date] = mapped_column(Date, nullable=True)
    # [v2.1] Qué plan se pagó y en qué cuenta Culqi entró el dinero.
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("planes.id"), nullable=True)
    cuenta_culqi_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cuentas_culqi.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    suscripcion: Mapped["Suscripcion"] = relationship("Suscripcion", back_populates="pagos")


class OperacionDiaria(Base):
    """Contador de operaciones por negocio por día (para límite trial)"""
    __tablename__ = "operaciones_diarias"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    cantidad: Mapped[int] = mapped_column(Integer, default=0)


class EnlacePago(Base):
    """[v2.3] Enlace de pago fuera de la app (correo / WhatsApp → página /pagar de la landing).

    El token va solo en el enlace: aquí se guarda su hash SHA-256. Vence (expira_en)
    y es de un solo uso (usado_en se llena con el pago exitoso). Solo sirve para
    pagar el plan de ESE negocio: no da acceso a sus datos.
    """
    __tablename__ = "enlaces_pago"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    origen: Mapped[str] = mapped_column(String(20), default="panel")      # panel | correo
    expira_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    usado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    culqi_charge_id: Mapped[str] = mapped_column(String(100), nullable=True)
    # [v2.3] Cobro en curso: evita pagar dos veces el mismo enlace desde dos pestañas.
    # El reintento con 3D Secure usa el MISMO token de Culqi y sí se permite.
    cobro_en_curso_hasta: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    cobro_culqi_token: Mapped[str] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
