import uuid
from datetime import datetime
from enum import Enum as PyEnum
from sqlalchemy import (
    String, DateTime, Boolean, ForeignKey, Numeric, Text,
    Enum, func, Index, text
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


class TipoPago(str, PyEnum):
    CONTADO = "CONTADO"
    CREDITO = "CREDITO"  # genera fiado automáticamente


class MetodoPago(str, PyEnum):
    EFECTIVO = "EFECTIVO"
    YAPE     = "YAPE"
    PLIN     = "PLIN"
    IZIPAY   = "IZIPAY"
    TARJETA  = "TARJETA"
    MIXTO    = "MIXTO"


class EstadoVenta(str, PyEnum):
    ACTIVA  = "ACTIVA"
    ANULADA = "ANULADA"


class Venta(Base):
    """
    Registro de venta. No es POS — solo registra el total y los productos.
    - CONTADO: se cobra en el momento (metodo_pago requerido)
    - CREDITO: genera automáticamente un MovimientoCliente de tipo FIADO

    IGV preparado para SUNAT/Contabilidad:
    - subtotal: suma de líneas sin IGV
    - igv: monto de IGV (18% por defecto)
    - total: subtotal + igv  (precio_venta del producto YA incluye IGV → igv = 0)

    En bodega peruana: los precios generalmente ya incluyen IGV,
    así que igv = 0 y total = subtotal por defecto.
    El campo existe para negocios que necesiten separar IGV (SUNAT).
    """
    __tablename__ = "ventas"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    codigo: Mapped[str] = mapped_column(String(20), index=True)  # VTA-000001

    tipo_pago: Mapped[TipoPago] = mapped_column(Enum(TipoPago))
    metodo_pago: Mapped[MetodoPago] = mapped_column(Enum(MetodoPago), nullable=True)  # null si es crédito

    cliente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clientes.id"), nullable=True)
    # Si es CREDITO, se crea un MovimientoCliente de tipo FIADO
    movimiento_fiado_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("movimientos_clientes.id"), nullable=True
    )

    # Totales
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2))  # suma de líneas
    igv: Mapped[float] = mapped_column(Numeric(12, 2), default=0.00)
    total: Mapped[float] = mapped_column(Numeric(12, 2))

    estado: Mapped[EstadoVenta] = mapped_column(Enum(EstadoVenta), default=EstadoVenta.ACTIVA)
    notas: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    detalles: Mapped[list["DetalleVenta"]] = relationship(
        "DetalleVenta", back_populates="venta", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_ventas_negocio", "negocio_id"),
        Index("ix_ventas_negocio_cliente", "negocio_id", "cliente_id"),
    )


class DetalleVenta(Base):
    """Línea de producto dentro de una venta."""
    __tablename__ = "detalles_venta"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    venta_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ventas.id"), index=True)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    producto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("productos.id"), nullable=True)

    descripcion: Mapped[str] = mapped_column(String(300))   # nombre del producto al momento de venta
    cantidad: Mapped[float] = mapped_column(Numeric(12, 3))
    precio_unitario: Mapped[float] = mapped_column(Numeric(12, 2))
    descuento: Mapped[float] = mapped_column(Numeric(12, 2), default=0.00)
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2))  # cantidad * precio - descuento
    costo_unitario: Mapped[float] = mapped_column(Numeric(12, 4), default=0.00)  # costo al momento (para margen)

    venta: Mapped["Venta"] = relationship("Venta", back_populates="detalles")
    producto: Mapped["Producto"] = relationship("Producto", back_populates="detalles_venta")
