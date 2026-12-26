import uuid
from datetime import datetime
from enum import Enum as PyEnum
from sqlalchemy import String, DateTime, Boolean, ForeignKey, Numeric, Text, Enum, func, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


class EstadoCliente(str, PyEnum):
    ACTIVO = "ACTIVO"
    INACTIVO = "INACTIVO"


class TipoMovimiento(str, PyEnum):
    FIADO = "FIADO"
    PAGO = "PAGO"


class Cliente(Base):
    __tablename__ = "clientes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    codigo: Mapped[str] = mapped_column(String(20), index=True)  # CLI-000001
    nombre: Mapped[str] = mapped_column(String(200))
    celular: Mapped[str] = mapped_column(String(20))
    whatsapp_validado: Mapped[bool] = mapped_column(Boolean, default=False)
    es_favorito: Mapped[bool] = mapped_column(Boolean, default=False)
    estado: Mapped[EstadoCliente] = mapped_column(Enum(EstadoCliente), default=EstadoCliente.ACTIVO)
    saldo: Mapped[float] = mapped_column(Numeric(12, 2), default=0.00)
    notas: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    negocio: Mapped["Negocio"] = relationship("Negocio", back_populates="clientes")
    movimientos: Mapped[list["MovimientoCliente"]] = relationship(
        "MovimientoCliente", back_populates="cliente", order_by="MovimientoCliente.created_at.desc()"
    )

    __table_args__ = (
        Index("ix_clientes_negocio_celular", "negocio_id", "celular"),
        Index("ix_clientes_negocio_nombre", "negocio_id", "nombre"),
    )


class MovimientoCliente(Base):
    __tablename__ = "movimientos_clientes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    cliente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clientes.id"), index=True)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    tipo: Mapped[TipoMovimiento] = mapped_column(Enum(TipoMovimiento))
    descripcion: Mapped[str] = mapped_column(String(500), nullable=True)
    monto: Mapped[float] = mapped_column(Numeric(12, 2))
    saldo_anterior: Mapped[float] = mapped_column(Numeric(12, 2))
    saldo_resultante: Mapped[float] = mapped_column(Numeric(12, 2))
    transcripcion_voz: Mapped[str] = mapped_column(Text, nullable=True)
    eliminado: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Vínculo opcional a un producto del inventario: si un FIADO corresponde a
    # un producto que sí está en inventario, se usa para descontar stock
    # automáticamente (no bloquea el fiado si el producto no existe/no se linkeó).
    producto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("productos.id"), nullable=True)
    cantidad: Mapped[float] = mapped_column(Numeric(12, 3), nullable=True)

    # [v2.2] Cobro: método de cada parte (EFECTIVO, YAPE, PLIN, IZIPAY, TARJETA); las partes
    # de un mismo cobro dividido comparten grupo_pago. Vacío en fiados y cobros antiguos.
    metodo_pago: Mapped[str] = mapped_column(String(20), nullable=True)
    referencia: Mapped[str] = mapped_column(String(60), nullable=True)
    grupo_pago: Mapped[uuid.UUID] = mapped_column(nullable=True, index=True)

    cliente: Mapped["Cliente"] = relationship("Cliente", back_populates="movimientos")
