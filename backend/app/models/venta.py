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

    # ── [v2.2] Pago dividido, correcciones y anulación ──────────────────────
    # Parte de la venta que quedó al fiado (pago dividido con fiado parcial).
    monto_fiado: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default=text("0"))
    corregida: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    anulacion_solicitada_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    anulacion_solicitada_por: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    anulacion_motivo: Mapped[str] = mapped_column(String(300), nullable=True)
    anulada_por: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    anulada_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)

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


class PagoVenta(Base):
    """[v2.2] Cada parte del pago de una venta (EFECTIVO, YAPE, PLIN, IZIPAY, TARJETA
    o FIADO). Una venta normal tiene una sola fila; el pago dividido, varias."""
    __tablename__ = "pagos_venta"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    venta_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ventas.id"), index=True)
    metodo: Mapped[str] = mapped_column(String(15))
    monto: Mapped[float] = mapped_column(Numeric(12, 2))
    referencia: Mapped[str] = mapped_column(String(50), nullable=True)   # N° de operación
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CambioVenta(Base):
    """[v2.2] Historial de una venta: correcciones de pago o productos, solicitudes de
    anulación, rechazos y anulación (quién, cuándo, motivo, antes y después)."""
    __tablename__ = "cambios_venta"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    venta_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ventas.id"), index=True)
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    tipo: Mapped[str] = mapped_column(String(25))   # PAGO | PRODUCTOS | SOLICITUD_ANULACION | RECHAZO_ANULACION | ANULACION
    motivo: Mapped[str] = mapped_column(String(300), nullable=True)
    antes: Mapped[str] = mapped_column(Text, nullable=True)     # JSON
    despues: Mapped[str] = mapped_column(Text, nullable=True)   # JSON
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
