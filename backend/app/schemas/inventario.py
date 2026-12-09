from pydantic import BaseModel, Field
from uuid import UUID
from datetime import datetime, date
from typing import Optional
from app.models.inventario import UnidadMedida, AfectacionIGV, TipoKardex


# ── Categorías ────────────────────────────────────────────────────────────────

class CategoriaCreate(BaseModel):
    nombre: str
    color: Optional[str] = None
    icono: Optional[str] = None


class CategoriaUpdate(BaseModel):
    nombre: Optional[str] = None
    color: Optional[str] = None
    icono: Optional[str] = None
    activo: Optional[bool] = None


class CategoriaResponse(BaseModel):
    id: UUID
    nombre: str
    color: Optional[str]
    icono: Optional[str]
    activo: bool

    class Config:
        from_attributes = True


# ── Productos ─────────────────────────────────────────────────────────────────

class ProductoCreate(BaseModel):
    nombre: str
    descripcion: Optional[str] = None
    codigo: Optional[str] = None
    categoria_id: Optional[UUID] = None
    proveedor_id: Optional[UUID] = None

    unidad_venta: UnidadMedida = UnidadMedida.UND
    unidad_compra: UnidadMedida = UnidadMedida.UND
    factor_conversion: float = Field(default=1.0, ge=0.001)

    precio_venta: float = Field(default=0.0, ge=0)
    costo_promedio: float = Field(default=0.0, ge=0)
    stock_actual: float = Field(default=0.0)
    stock_minimo: float = Field(default=0.0, ge=0)

    fecha_vencimiento: Optional[date] = None
    dias_alerta_vencimiento: int = 30
    afectacion_igv: AfectacionIGV = AfectacionIGV.GRAVADO


class ProductoUpdate(BaseModel):
    nombre: Optional[str] = None
    descripcion: Optional[str] = None
    codigo: Optional[str] = None
    categoria_id: Optional[UUID] = None
    proveedor_id: Optional[UUID] = None

    unidad_venta: Optional[UnidadMedida] = None
    unidad_compra: Optional[UnidadMedida] = None
    factor_conversion: Optional[float] = Field(default=None, ge=0.001)

    precio_venta: Optional[float] = Field(default=None, ge=0)
    stock_minimo: Optional[float] = Field(default=None, ge=0)

    fecha_vencimiento: Optional[date] = None
    dias_alerta_vencimiento: Optional[int] = None
    afectacion_igv: Optional[AfectacionIGV] = None
    activo: Optional[bool] = None


class ProductoResponse(BaseModel):
    id: UUID
    codigo: Optional[str]
    nombre: str
    descripcion: Optional[str]
    categoria_id: Optional[UUID]
    proveedor_id: Optional[UUID]

    unidad_venta: str
    unidad_compra: str
    factor_conversion: float

    precio_venta: float
    costo_promedio: float
    stock_actual: float
    stock_minimo: float

    fecha_vencimiento: Optional[date]
    dias_alerta_vencimiento: int
    afectacion_igv: str

    activo: bool
    alerta_stock: bool = False   # computed: stock_actual <= stock_minimo
    alerta_vencimiento: bool = False  # computed: vence pronto

    class Config:
        from_attributes = True


# ── Ajuste de stock ───────────────────────────────────────────────────────────

class AjusteStockRequest(BaseModel):
    cantidad: float  # positivo o negativo
    descripcion: Optional[str] = None


# ── Kardex ────────────────────────────────────────────────────────────────────

class KardexResponse(BaseModel):
    id: UUID
    tipo: TipoKardex
    cantidad: float
    costo_unitario: float
    precio_unitario: float
    saldo_resultante: float
    referencia_tipo: Optional[str]
    descripcion: Optional[str]
    created_at: datetime
    # [v2.2] entradas por compra
    proveedor_id: Optional[UUID] = None
    proveedor_nombre: Optional[str] = None
    compra_id: Optional[UUID] = None
    comprobante: Optional[str] = None

    class Config:
        from_attributes = True


# ── Alertas ───────────────────────────────────────────────────────────────────

class AlertaResponse(BaseModel):
    productos_bajo_stock: list[ProductoResponse]
    productos_por_vencer: list[ProductoResponse]
