import uuid
from datetime import datetime, date
from enum import Enum as PyEnum
from sqlalchemy import (
    String, DateTime, Boolean, ForeignKey, Numeric, Text,
    Enum, func, Index, Integer, Float, Date, text
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


class UnidadMedida(str, PyEnum):
    UND = "UND"    # Unidad
    KG  = "KG"     # Kilogramo
    G   = "G"      # Gramo
    LT  = "LT"     # Litro
    ML  = "ML"     # Mililitro
    CJA = "CJA"    # Caja
    BOL = "BOL"    # Bolsa
    DOC = "DOC"    # Docena (12 unds)
    PAQ = "PAQ"    # Paquete
    M   = "M"      # Metro
    SRV = "SRV"    # Servicio (no tiene stock físico)


class AfectacionIGV(str, PyEnum):
    GRAVADO   = "10"   # 18 % IGV
    EXONERADO = "20"   # 0 % - en lista SUNAT
    INAFECTO  = "30"   # no sujeto a IGV


class TipoKardex(str, PyEnum):
    ENTRADA_COMPRA    = "ENTRADA_COMPRA"
    SALIDA_VENTA      = "SALIDA_VENTA"
    AJUSTE_POSITIVO   = "AJUSTE_POSITIVO"
    AJUSTE_NEGATIVO   = "AJUSTE_NEGATIVO"
    DEVOLUCION_VENTA  = "DEVOLUCION_VENTA"
    DEVOLUCION_COMPRA = "DEVOLUCION_COMPRA"


class Categoria(Base):
    __tablename__ = "categorias"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    nombre: Mapped[str] = mapped_column(String(100))
    color: Mapped[str] = mapped_column(String(7), nullable=True)   # hex color
    icono: Mapped[str] = mapped_column(String(50), nullable=True)  # ionicons name
    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    productos: Mapped[list["Producto"]] = relationship("Producto", back_populates="categoria")

    __table_args__ = (
        Index("ix_categorias_negocio", "negocio_id"),
    )


class Producto(Base):
    """
    Unidades de medida:
      unidad_venta    → cómo se vende al cliente (UND, KG, LT …)
      unidad_compra   → cómo lo recibe el proveedor (puede ser CJA, DOC, PAQ …)
      factor_conversion → cuántas unidades_venta hay en 1 unidad_compra
        Ej: unidad_venta=UND, unidad_compra=CJA, factor=12  →  1 caja = 12 und
    """
    __tablename__ = "productos"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    codigo: Mapped[str] = mapped_column(String(30), nullable=True, index=True)  # SKU / código de barras
    nombre: Mapped[str] = mapped_column(String(200))
    descripcion: Mapped[str] = mapped_column(Text, nullable=True)

    categoria_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("categorias.id"), nullable=True, index=True)
    proveedor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proveedores.id"), nullable=True)  # proveedor principal

    # Unidades de medida
    unidad_venta: Mapped[UnidadMedida] = mapped_column(Enum(UnidadMedida), default=UnidadMedida.UND)
    unidad_compra: Mapped[UnidadMedida] = mapped_column(Enum(UnidadMedida), default=UnidadMedida.UND)
    factor_conversion: Mapped[float] = mapped_column(Float, default=1.0)  # unidades_venta por unidad_compra

    # Precios
    precio_venta: Mapped[float] = mapped_column(Numeric(12, 2), default=0.00)   # precio con IGV si aplica
    costo_promedio: Mapped[float] = mapped_column(Numeric(12, 4), default=0.00) # costo promedio ponderado

    # Stock
    stock_actual: Mapped[float] = mapped_column(Float, default=0.0)    # en unidad_venta
    stock_minimo: Mapped[float] = mapped_column(Float, default=0.0)    # alerta cuando stock <= este

    # Vencimiento
    fecha_vencimiento: Mapped[date] = mapped_column(Date, nullable=True)
    dias_alerta_vencimiento: Mapped[int] = mapped_column(Integer, default=30)  # alertar X días antes

    # IGV (preparar camino para SUNAT / Contabilidad)
    afectacion_igv: Mapped[AfectacionIGV] = mapped_column(
        Enum(AfectacionIGV), default=AfectacionIGV.GRAVADO
    )

    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    # [v2.2] Producto creado desde una compra a proveedor sin precio de venta: no se
    # puede vender hasta que el administrador le ponga precio.
    precio_pendiente: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    categoria: Mapped["Categoria"] = relationship("Categoria", back_populates="productos")
    kardex: Mapped[list["MovimientoKardex"]] = relationship(
        "MovimientoKardex", back_populates="producto", order_by="MovimientoKardex.created_at.desc()"
    )
    detalles_venta: Mapped[list["DetalleVenta"]] = relationship("DetalleVenta", back_populates="producto")
    detalles_compra: Mapped[list["DetalleCompra"]] = relationship("DetalleCompra", back_populates="producto")

    __table_args__ = (
        Index("ix_productos_negocio_nombre", "negocio_id", "nombre"),
        Index("ix_productos_negocio_codigo", "negocio_id", "codigo"),
    )


class MovimientoKardex(Base):
    """Registro histórico de todos los movimientos de stock de un producto."""
    __tablename__ = "kardex"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    producto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("productos.id"), index=True)
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=True)

    tipo: Mapped[TipoKardex] = mapped_column(Enum(TipoKardex))
    cantidad: Mapped[float] = mapped_column(Float)              # positivo siempre; tipo indica dirección
    costo_unitario: Mapped[float] = mapped_column(Numeric(12, 4), default=0.0)  # costo al momento
    precio_unitario: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0) # precio de venta si aplica
    saldo_resultante: Mapped[float] = mapped_column(Float)      # stock después del movimiento

    # Referencia al documento origen
    referencia_tipo: Mapped[str] = mapped_column(String(20), nullable=True)  # 'VENTA', 'COMPRA', 'AJUSTE'
    referencia_id: Mapped[uuid.UUID] = mapped_column(nullable=True)
    # [v2.2] Entradas por compra: de qué proveedor y de qué comprobante vinieron
    proveedor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proveedores.id"), nullable=True, index=True)
    compra_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("movimientos_proveedores.id"), nullable=True, index=True)

    descripcion: Mapped[str] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    producto: Mapped["Producto"] = relationship("Producto", back_populates="kardex")

    __table_args__ = (
        Index("ix_kardex_negocio_producto", "negocio_id", "producto_id"),
    )


class HistorialPrecio(Base):
    """[v2.2] Cada cambio del precio de venta: quién, cuándo, de cuánto a cuánto y
    por qué (compra, Excel de precios o edición manual)."""
    __tablename__ = "historial_precios"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    producto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("productos.id"), index=True)
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    compra_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("movimientos_proveedores.id"), nullable=True)
    precio_anterior: Mapped[float] = mapped_column(Numeric(12, 2))
    precio_nuevo: Mapped[float] = mapped_column(Numeric(12, 2))
    costo_unitario: Mapped[float] = mapped_column(Numeric(12, 4), nullable=True)  # costo al momento
    origen: Mapped[str] = mapped_column(String(10))   # COMPRA | EXCEL | MANUAL
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AliasProducto(Base):
    """[v2.2] Cómo llama el negocio a un producto al dictar ("gaseosa" → Inca Kola 500ml).
    Se aprende cuando el vendedor corrige lo que la voz no encontró."""
    __tablename__ = "alias_productos"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)
    alias: Mapped[str] = mapped_column(String(120))
    producto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("productos.id"), index=True)
    usos: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (Index("ux_alias_productos", "negocio_id", "alias", unique=True),)
