"""
[v2.1] Planes de suscripción, cuenta de cobro Culqi y consumo de IA.

[APRENDE] Antes los planes estaban "a fuego" en el código (1/3/5/10
dispositivos, nombres, 30 días) y solo el precio vivía en configuracion_sistema.
Ahora TODO está en tablas que el superadmin controla desde la app:

  cuentas_culqi  → a qué cuenta Culqi entra el dinero de cada plan
  planes         → precio, dispositivos, días, MINUTOS DE VOZ por mes
  modelos_ia     → precio que cobra OpenAI por cada modelo (para costear)
  consumo_ia     → cada uso de IA: segundos de audio, tokens, costo en USD.
                   NUNCA se borra (ni al eliminar un negocio): es la base para
                   saber si cada plan es rentable.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.cifrado import SecretoCifrado
from app.db.base import Base


class CuentaCulqi(Base):
    __tablename__ = "cuentas_culqi"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(100))
    modo: Mapped[str] = mapped_column(String(10), default="test")          # test | live
    public_key: Mapped[str] = mapped_column(String(200), default="")
    # [v2.3] Se guarda CIFRADA en la BD (app/core/cifrado.py); en Python se lee en claro.
    secret_key: Mapped[str] = mapped_column(SecretoCifrado(600), nullable=True)    # nunca sale completa por la API
    activa: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Plan(Base):
    __tablename__ = "planes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    nombre: Mapped[str] = mapped_column(String(100))
    descripcion: Mapped[str] = mapped_column(Text, nullable=True)
    dispositivos: Mapped[int] = mapped_column(Integer)
    precio_cents: Mapped[int] = mapped_column(Integer)                     # en céntimos de sol, IGV incluido
    duracion_dias: Mapped[int] = mapped_column(Integer, default=30, server_default=text("30"))
    minutos_voz_mes: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    cuenta_culqi_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cuentas_culqi.id"))
    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    destacado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    orden: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    # [v2.1] true: el precio lo calcula Postgres (trigger, migración 0015) con
    # parametros_precio cada vez que cambian dispositivos, minutos o costos.
    precio_automatico: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    cuenta_culqi: Mapped[CuentaCulqi] = relationship(CuentaCulqi, lazy="joined")


class ModeloIA(Base):
    __tablename__ = "modelos_ia"

    modelo: Mapped[str] = mapped_column(String(60), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20))                          # transcripcion | texto
    usd_por_minuto: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=True)
    usd_entrada_millon: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=True)
    usd_salida_millon: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=True)
    se_apaga_el: Mapped[date] = mapped_column(Date, nullable=True)
    nota: Mapped[str] = mapped_column(String(200), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ConsumoIA(Base):
    __tablename__ = "consumo_ia"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # Sin FK a negocios a propósito: el consumo se conserva aunque el negocio
    # se elimine (no tiene datos personales: solo ids, segundos, tokens y costo).
    negocio_id: Mapped[uuid.UUID] = mapped_column(index=False)
    usuario_id: Mapped[uuid.UUID] = mapped_column(nullable=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(nullable=True)
    funcion: Mapped[str] = mapped_column(String(30))                       # voz_cliente | voz_proveedor | voz_venta
    modelo_transcripcion: Mapped[str] = mapped_column(String(60), nullable=True)
    segundos_audio: Mapped[Decimal] = mapped_column(Numeric(9, 2), default=0, server_default=text("0"))
    modelo_texto: Mapped[str] = mapped_column(String(60), nullable=True)
    tokens_entrada: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    tokens_salida: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    costo_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=0, server_default=text("0"))
    clave_propia: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    exito: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_consumo_ia_negocio_fecha", "negocio_id", "created_at"),)


class ParametrosPrecio(Base):
    """[v2.1] Una sola fila (id=1): costos y margen con que se calcula el precio automático."""
    __tablename__ = "parametros_precio"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    tipo_cambio: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    segundos_por_comando: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    tokens_entrada: Mapped[int] = mapped_column(Integer)
    tokens_salida: Mapped[int] = mapped_column(Integer)
    retencion_no_domiciliados: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    igv: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    culqi_pct: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    culqi_fijo_cents: Mapped[int] = mapped_column(Integer)
    renta: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    costo_fijo_mensual_cents: Mapped[int] = mapped_column(Integer)
    clientes_estimados: Mapped[int] = mapped_column(Integer)
    uso_minutos: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    margen_objetivo: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    cargo_por_dispositivo_cents: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
