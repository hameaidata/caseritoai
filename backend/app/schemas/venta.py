from pydantic import BaseModel, Field
from uuid import UUID
from datetime import datetime
from typing import Optional
from app.models.venta import TipoPago, MetodoPago, EstadoVenta


class DetalleVentaCreate(BaseModel):
    producto_id: Optional[UUID] = None
    descripcion: str              # nombre del producto (o descripción manual)
    cantidad: float = Field(gt=0)
    precio_unitario: float = Field(ge=0)
    descuento: float = Field(default=0.0, ge=0)


class DetalleVentaResponse(BaseModel):
    id: UUID
    producto_id: Optional[UUID]
    descripcion: str
    cantidad: float
    precio_unitario: float
    descuento: float
    subtotal: float
    costo_unitario: float

    class Config:
        from_attributes = True


class VentaCreate(BaseModel):
    tipo_pago: TipoPago
    metodo_pago: Optional[MetodoPago] = None   # requerido si CONTADO
    cliente_id: Optional[UUID] = None          # requerido si CREDITO
    igv: float = Field(default=0.0, ge=0)     # monto de IGV separado (0 si precio ya incluye IGV)
    notas: Optional[str] = None
    detalles: list[DetalleVentaCreate]


class VentaResponse(BaseModel):
    id: UUID
    codigo: str
    tipo_pago: TipoPago
    metodo_pago: Optional[MetodoPago]
    cliente_id: Optional[UUID]
    subtotal: float
    igv: float
    total: float
    estado: EstadoVenta
    notas: Optional[str]
    created_at: datetime
    detalles: list[DetalleVentaResponse] = []

    class Config:
        from_attributes = True
