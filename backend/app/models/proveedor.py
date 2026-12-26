import uuid
from datetime import date, datetime
from enum import Enum as PyEnum
from sqlalchemy import (String, DateTime, Date, Boolean, ForeignKey, Numeric, Text, Enum, func, Index, Float,
                        Integer, text)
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
    # [v2.2] RUC (PE) / RUT (CL) / NIT (BO, CO), validado con el país del negocio
    ruc: Mapped[str] = mapped_column(String(20), nullable=True)
    nombre_comercial: Mapped[str] = mapped_column(String(200), nullable=True)
    direccion: Mapped[str] = mapped_column(String(300), nullable=True)
    email: Mapped[str] = mapped_column(String(150), nullable=True)
    vendedor: Mapped[str] = mapped_column(String(100), nullable=True)
    # Días de crédito habituales: la fecha de vencimiento de una compra al crédito se llena sola
    dias_credito: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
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

    # ── [v2.2] Comprobante y cuentas por pagar ──────────────────────────────
    # COMPRA: el comprobante del proveedor (tipo, serie-número, emisión, moneda,
    # contado/crédito, vencimiento y cuánto se le ha pagado ya).
    # PAGO: fecha del pago (fecha_emision), medio y número de operación; se
    # aplica a una o varias compras en aplicaciones_pago.
    tipo_comprobante: Mapped[str] = mapped_column(String(20), nullable=True)  # FACTURA, BOLETA, NOTA_CREDITO…
    serie: Mapped[str] = mapped_column(String(10), nullable=True)
    numero: Mapped[str] = mapped_column(String(20), nullable=True)
    fecha_emision: Mapped[date] = mapped_column(Date, nullable=True)
    moneda: Mapped[str] = mapped_column(String(3), nullable=True)              # PEN, CLP, BOB, COP o USD
    tipo_cambio: Mapped[float] = mapped_column(Numeric(12, 4), nullable=True)  # solo si moneda ≠ la del país
    monto_moneda: Mapped[float] = mapped_column(Numeric(14, 2), nullable=True) # total en la moneda del comprobante
    condicion: Mapped[str] = mapped_column(String(10), nullable=True)          # CONTADO | CREDITO
    fecha_vencimiento: Mapped[date] = mapped_column(Date, nullable=True)
    monto_pagado: Mapped[float] = mapped_column(Numeric(12, 2), default=0, server_default=text("0"))
    medio_pago: Mapped[str] = mapped_column(String(20), nullable=True)         # EFECTIVO, YAPE, TRANSFERENCIA…
    numero_operacion: Mapped[str] = mapped_column(String(50), nullable=True)
    origen: Mapped[str] = mapped_column(String(10), nullable=True)             # MANUAL, EXCEL, VOZ, XML, DOCUMENTO
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    # [v2.2] COMPRA: ¿ya está en el inventario? COMPLETO | PENDIENTE (sin productos o con
    # líneas por resolver) | NO_APLICA (el administrador dijo que no lleva productos)
    inventario_estado: Mapped[str] = mapped_column(String(10), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        # Un mismo comprobante no se registra dos veces (Excel subido de nuevo, voz repetida…)
        Index("ux_compras_comprobante", "proveedor_id", "tipo_comprobante", "serie", "numero", unique=True,
              postgresql_where=text("eliminado = false and serie is not null and numero is not null")),
        # [v2.2] por proveedor, la serie-número no se repite aunque cambie el tipo (migración 0023)
        Index("ux_compras_proveedor_serie_numero", "proveedor_id", "serie", "numero", unique=True,
              postgresql_where=text("tipo = 'COMPRA' and eliminado = false and serie is not null and numero is not null")),
        Index("ux_compras_proveedor_numero_sin_serie", "proveedor_id", "numero", unique=True,
              postgresql_where=text("tipo = 'COMPRA' and eliminado = false and serie is null and numero is not null")),
    )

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
    # [v2.2] NULL = línea "por asociar" (no se reconoció el producto; no movió stock todavía)
    producto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("productos.id"), index=True, nullable=True)
    codigo_proveedor: Mapped[str] = mapped_column(String(50), nullable=True)   # código en la boleta del proveedor
    presentacion: Mapped[str] = mapped_column(String(50), nullable=True)       # "1 CAJA", "3 UNDS"…
    # [v2.2] INVENTARIO (su producto) | NUEVO (producto creado desde esta compra) |
    # YA_INGRESADO (ya se había cargado a mano: no mueve stock) | NO_INVENTARIO
    # (flete, bolsas…) | PENDIENTE (por resolver, no movió stock)
    destino: Mapped[str] = mapped_column(String(15), nullable=True)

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


class AplicacionPago(Base):
    """[v2.2] Cuánto de un PAGO (o nota de crédito) se aplicó a cada COMPRA."""
    __tablename__ = "aplicaciones_pago"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    pago_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("movimientos_proveedores.id"), index=True)
    compra_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("movimientos_proveedores.id"), index=True)
    monto: Mapped[float] = mapped_column(Numeric(12, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProductoProveedor(Base):
    """[v2.2] Equivalencia código del proveedor → producto del negocio, y último
    costo con ese proveedor (para reconocer las líneas de la próxima boleta y
    comparar quién vende más barato)."""
    __tablename__ = "productos_proveedor"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    proveedor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proveedores.id"), index=True)
    producto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("productos.id"), index=True)
    codigo_proveedor: Mapped[str] = mapped_column(String(50), nullable=True)
    descripcion_proveedor: Mapped[str] = mapped_column(String(300), nullable=True)
    ultimo_costo: Mapped[float] = mapped_column(Numeric(12, 4), nullable=True)   # por unidad de venta
    ultima_compra: Mapped[date] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ux_productos_proveedor", "proveedor_id", "producto_id", unique=True),
    )
