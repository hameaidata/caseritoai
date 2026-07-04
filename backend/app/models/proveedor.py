import uuid
from datetime import datetime
from enum import Enum as PyEnum
from sqlalchemy import String, DateTime, Boolean, ForeignKey, Numeric, Text, Enum, func, Index, Float, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


class TipoMovimientoProveedor(str, PyEnum):
    COMPRA = "COMPRA"
    PAGO   = "PAGO"


class Proveedor(Base):
    __tablename__ = "proveedores"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    codigo: Mapped[str] = mapped_column(String(20), index=True)  # PROV-000001
    nombre: Mapped[str] = mapped_column(String(200))
    celular: Mapped[str] = mapped_column(String(20), nullable=True)
    ruc: Mapped[str] = mapped_column(String(11), nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text('true'))
    saldo: Mapped[float] = mapped_column(Numeric(12, 2), default=0.00)
    notas: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    negocio: Mapped["Negocio"] = relationship("Negocio", back_populates="proveedores")
    movimientos: Mapped[list["MovimientoProveedor"]] = relationship(
        "MovimientoProveedor", back_populates="proveedor", order_by="MovimientoProveedor.created_at.desc()"
    )

    __table_args__ = (
        Index("ix_proveedores_negocio_nombre", "negocio_id", "nombre"),
    )


class MovimientoProveedor(Base):
    __tablename__ = "movimientos_proveedores"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    proveedor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proveedores.id"), index=True)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    tipo: Mapped[TipoMovimientoProveedor] = mapped_column(Enum(TipoMovimientoProveedor))
    descripcion: Mapped[str] = mapped_column(String(500), nullable=True)
    monto: Mapped[float] = mapped_column(Numeric(12, 2))        # total a pagar al proveedor
    saldo_anterior: Mapped[float] = mapped_column(Numeric(12, 2))
    saldo_resultante: Mapped[float] = mapped_column(Numeric(12, 2))
    transcripcion_voz: Mapped[str] = mapped_column(Text, nullable=True)
    eliminado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))

    # IGV (para contabilidad y SUNAT)
    tiene_igv: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    subtotal_sin_igv: Mapped[float] = mapped_column(Numeric(12, 2), nullable=True)
    monto_igv: Mapped[float] = mapped_column(Numeric(12, 2), nullable=True)
    numero_comprobante: Mapped[str] = mapped_column(String(50), nullable=True)  # factura / boleta del prov.

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    proveedor: Mapped["Proveedor"] = relationship("Proveedor", back_populates="movimientos")
    detalles: Mapped[list["DetalleCompra"]] = relationship(
        "DetalleCompra", back_populates="movimiento", cascade="all, delete-orphan"
    )


class DetalleCompra(Base):
    """
    Línea de producto dentro de una compra a proveedor.
    Gestiona la conversión unidad_compra → unidad_venta para actualizar stock.

    Ej: se compran 2 CAJAS de Aceite Primor.
        producto.unidad_compra = CJA, producto.factor_conversion = 12
        cantidad_compra = 2  →  cantidad_stock = 24 UND
        costo por UND = precio_caja / 12
    """
    __tablename__ = "detalles_compra"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    movimiento_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("movimientos_proveedores.id"), index=True)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    producto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("productos.id"), index=True)

    descripcion: Mapped[str] = mapped_column(String(300))     # nombre del producto al momento
    unidad_compra: Mapped[str] = mapped_column(String(10))    # unidad en que llegó (CJA, DOC, UND…)
    cantidad_compra: Mapped[float] = mapped_column(Float)      # cuántas unidades_compra llegaron
    factor_conversion: Mapped[float] = mapped_column(Float, default=1.0)
    cantidad_stock: Mapped[float] = mapped_column(Float)       # cantidad_compra * factor → en unidad_venta

    costo_unitario_compra: Mapped[float] = mapped_column(Numeric(12, 4))  # costo por unidad_compra
    costo_unitario_stock: Mapped[float] = mapped_column(Numeric(12, 4))   # costo por unidad_venta
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2))               # cantidad_compra * costo_unitario_compra

    movimiento: Mapped["MovimientoProveedor"] = relationship("MovimientoProveedor", back_populates="detalles")
    producto: Mapped["Producto"] = relationship("Producto", back_populates="detalles_compra")
