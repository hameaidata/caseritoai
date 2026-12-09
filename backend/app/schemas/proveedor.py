from pydantic import BaseModel, Field
from uuid import UUID
from datetime import date, datetime
from typing import Optional
from app.models.proveedor import TipoMovimientoProveedor


class ProveedorCreate(BaseModel):
    nombre: str = Field(min_length=1, max_length=200)
    celular: Optional[str] = None
    ruc: Optional[str] = None                     # [v2.2] RUC / RUT / NIT según el país del negocio
    notas: Optional[str] = None
    nombre_comercial: Optional[str] = Field(None, max_length=200)
    direccion: Optional[str] = Field(None, max_length=300)
    email: Optional[str] = Field(None, max_length=150)
    vendedor: Optional[str] = Field(None, max_length=100)
    dias_credito: Optional[int] = Field(None, ge=0, le=365)


class ProveedorUpdate(BaseModel):
    nombre: Optional[str] = None
    celular: Optional[str] = None
    ruc: Optional[str] = None
    activo: Optional[bool] = None
    notas: Optional[str] = None
    nombre_comercial: Optional[str] = Field(None, max_length=200)
    direccion: Optional[str] = Field(None, max_length=300)
    email: Optional[str] = Field(None, max_length=150)
    vendedor: Optional[str] = Field(None, max_length=100)
    dias_credito: Optional[int] = Field(None, ge=0, le=365)


class ProveedorResponse(BaseModel):
    id: UUID
    codigo: str
    nombre: str
    celular: Optional[str]
    ruc: Optional[str]
    activo: bool
    saldo: Optional[float] = None     # [v2.2] None para empleados (no ven montos)
    created_at: datetime
    nombre_comercial: Optional[str] = None
    direccion: Optional[str] = None
    email: Optional[str] = None
    vendedor: Optional[str] = None
    dias_credito: int = 0
    notas: Optional[str] = None

    class Config:
        from_attributes = True


# ── Detalle de compra (línea de producto) ────────────────────────────────────

class DetalleCompraCreate(BaseModel):
    producto_id: UUID
    cantidad_compra: float = Field(gt=0)
    costo_unitario_compra: float = Field(ge=0)


class DetalleCompraResponse(BaseModel):
    id: UUID
    producto_id: Optional[UUID]
    descripcion: str
    unidad_compra: str
    cantidad_compra: float
    factor_conversion: float
    cantidad_stock: float
    costo_unitario_compra: float
    costo_unitario_stock: float
    subtotal: float

    class Config:
        from_attributes = True


# ── Movimiento de proveedor ───────────────────────────────────────────────────

class MovimientoProveedorCreate(BaseModel):
    tipo: TipoMovimientoProveedor
    monto: float = Field(gt=0)
    descripcion: Optional[str] = None
    transcripcion_voz: Optional[str] = None

    # IGV (opcional, para SUNAT)
    tiene_igv: bool = False
    subtotal_sin_igv: Optional[float] = None
    monto_igv: Optional[float] = None
    numero_comprobante: Optional[str] = None

    # Líneas de producto (opcional, solo para COMPRA)
    detalles: list[DetalleCompraCreate] = []


class MovimientoProveedorUpdate(BaseModel):
    """
    Edición de un movimiento YA GUARDADO. Deliberadamente NO incluye monto,
    tipo, ni ningún campo que afecte el saldo (saldo_anterior/resultante,
    IGV) — esos quedan inmutables una vez creado el movimiento para no
    romper la integridad del historial financiero. Solo se puede corregir
    la descripción o el número de comprobante (ej. un error de tipeo).
    Cualquier usuario del negocio puede usar esto (a diferencia de borrar,
    que es solo-admin) — ver registrar_movimiento/eliminar_movimiento en
    proveedores.py.
    """
    descripcion: Optional[str] = None
    numero_comprobante: Optional[str] = None


class MovimientoProveedorResponse(BaseModel):
    id: UUID
    tipo: TipoMovimientoProveedor
    descripcion: Optional[str]
    monto: float
    saldo_anterior: float
    saldo_resultante: float
    eliminado: bool = False
    tiene_igv: bool = False
    subtotal_sin_igv: Optional[float]
    monto_igv: Optional[float]
    numero_comprobante: Optional[str]
    detalles: list[DetalleCompraResponse] = []
    created_at: datetime
    # [v2.2] comprobante y cuentas por pagar
    tipo_comprobante: Optional[str] = None
    fecha_emision: Optional[date] = None
    fecha_vencimiento: Optional[date] = None
    condicion: Optional[str] = None
    monto_pagado: Optional[float] = None
    medio_pago: Optional[str] = None
    numero_operacion: Optional[str] = None

    class Config:
        from_attributes = True


# ── Voz ───────────────────────────────────────────────────────────────────────

class VozRequest(BaseModel):
    texto: Optional[str] = None
    audio_base64: Optional[str] = None


class ItemVoz(BaseModel):
    descripcion: str
    monto: float
    confianza: str


class VozInterpretado(BaseModel):
    items: list[ItemVoz]
    transcripcion: str
