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


# ── [v2.2] Pago dividido ─────────────────────────────────────────────────────
METODOS_PAGO = ("EFECTIVO", "YAPE", "PLIN", "IZIPAY", "TARJETA", "FIADO")


class PagoVentaIn(BaseModel):
    metodo: str = Field(pattern="^(EFECTIVO|YAPE|PLIN|IZIPAY|TARJETA|FIADO)$")
    monto: float = Field(gt=0)
    referencia: Optional[str] = Field(None, max_length=50)


class PagoVentaOut(BaseModel):
    metodo: str
    monto: float
    referencia: Optional[str] = None


class VentaCreate(BaseModel):
    tipo_pago: TipoPago
    metodo_pago: Optional[MetodoPago] = None   # requerido si CONTADO
    cliente_id: Optional[UUID] = None          # requerido si CREDITO
    igv: float = Field(default=0.0, ge=0)     # monto de IGV separado (0 si precio ya incluye IGV)
    notas: Optional[str] = None
    detalles: list[DetalleVentaCreate]
    # [v2.2] Si viene, manda sobre tipo_pago/metodo_pago (hasta 4 partes; FIADO pide cliente)
    pagos: Optional[list[PagoVentaIn]] = Field(None, max_length=4)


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
    # [v2.2]
    pagos: list[PagoVentaOut] = []
    monto_fiado: float = 0
    corregida: bool = False
    anulacion_solicitada: bool = False
    anulacion_motivo: Optional[str] = None
    usuario_id: Optional[UUID] = None
    puede_corregir: bool = False      # el usuario actual puede corregirla (admin, o empleado el mismo día)

    class Config:
        from_attributes = True


class CorregirPagoRequest(BaseModel):
    pagos: list[PagoVentaIn] = Field(min_length=1, max_length=4)
    cliente_id: Optional[UUID] = None
    motivo: Optional[str] = Field(None, max_length=300)


class CorregirProductosRequest(BaseModel):
    detalles: list[DetalleVentaCreate] = Field(min_length=1)
    pagos: list[PagoVentaIn] = Field(min_length=1, max_length=4)
    cliente_id: Optional[UUID] = None
    motivo: Optional[str] = Field(None, max_length=300)


class MotivoRequest(BaseModel):
    motivo: str = Field(min_length=3, max_length=300)


class CambioVentaResponse(BaseModel):
    tipo: str
    motivo: Optional[str]
    usuario: Optional[str]
    fecha: datetime
    antes: Optional[dict] = None
    despues: Optional[dict] = None
