from pydantic import BaseModel
from uuid import UUID
from datetime import datetime
from typing import Optional, List
from app.models.cliente import EstadoCliente, TipoMovimiento


class ClienteCreate(BaseModel):
    nombre: str
    celular: str
    notas: Optional[str] = None


class ClienteUpdate(BaseModel):
    nombre: Optional[str] = None
    celular: Optional[str] = None
    whatsapp_validado: Optional[bool] = None
    es_favorito: Optional[bool] = None
    notas: Optional[str] = None
    estado: Optional[EstadoCliente] = None


class ClienteResponse(BaseModel):
    id: UUID
    codigo: str
    nombre: str
    celular: str
    whatsapp_validado: bool
    es_favorito: bool
    estado: EstadoCliente
    saldo: float
    created_at: datetime

    class Config:
        from_attributes = True


class MovimientoCreate(BaseModel):
    tipo: TipoMovimiento
    monto: float
    descripcion: Optional[str] = None
    transcripcion_voz: Optional[str] = None
    # Si el fiado corresponde a un producto real del inventario, se usa para
    # descontar stock automáticamente. Opcional: un fiado puede no estar
    # vinculado a ningún producto (no bloquea el registro).
    producto_id: Optional[UUID] = None
    cantidad: Optional[float] = None


class MovimientoResponse(BaseModel):
    id: UUID
    tipo: TipoMovimiento
    descripcion: Optional[str]
    monto: float
    saldo_anterior: float
    saldo_resultante: float
    eliminado: bool = False
    producto_id: Optional[UUID] = None
    cantidad: Optional[float] = None
    created_at: datetime

    class Config:
        from_attributes = True


class VozRequest(BaseModel):
    """Audio base64 o texto para interpretar"""
    texto: Optional[str] = None       # si ya viene transcrito
    audio_base64: Optional[str] = None  # audio para Whisper


class ItemVoz(BaseModel):
    descripcion: str
    monto: float
    confianza: str  # "alta" | "media" | "baja"


class VozInterpretado(BaseModel):
    items: List[ItemVoz]
    transcripcion: str
