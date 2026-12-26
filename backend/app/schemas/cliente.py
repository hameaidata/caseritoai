import re

from pydantic import BaseModel, Field, field_validator
from uuid import UUID
from datetime import datetime
from typing import List, Literal, Optional
from app.models.cliente import EstadoCliente, TipoMovimiento


def normalizar_celular(valor: str) -> str:
    """[v2.1] Deja solo dígitos y quita el prefijo de Perú (+51 / 0051) de los
    celulares, para que "+51 987 654 321" (como viene de los contactos del
    teléfono) y "987654321" sean el MISMO cliente. Antes un número largo de
    la agenda (>20 caracteres) hacía fallar el guardado sin explicación."""
    d = re.sub(r"\D", "", valor or "")
    if d.startswith("0051"):
        d = d[4:]
    if len(d) == 11 and d.startswith("519"):
        d = d[2:]
    if len(d) < 6:
        raise ValueError("El número es muy corto: revisa el celular")
    if len(d) > 15:
        raise ValueError("El número es muy largo: revisa el celular")
    return d


def _limpiar_nombre(valor: str) -> str:
    n = re.sub(r"\s+", " ", valor or "").strip()
    if len(n) < 2:
        raise ValueError("Escribe el nombre del cliente")
    return n[:200]


class ClienteCreate(BaseModel):
    nombre: str
    celular: str
    notas: Optional[str] = None

    @field_validator("celular")
    @classmethod
    def _celular(cls, v):
        return normalizar_celular(v)

    @field_validator("nombre")
    @classmethod
    def _nombre(cls, v):
        return _limpiar_nombre(v)


class ClienteUpdate(BaseModel):
    nombre: Optional[str] = None
    celular: Optional[str] = None

    @field_validator("celular")
    @classmethod
    def _celular(cls, v):
        return None if v is None else normalizar_celular(v)

    @field_validator("nombre")
    @classmethod
    def _nombre(cls, v):
        return None if v is None else _limpiar_nombre(v)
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
    monto: float = Field(gt=0)        # [v2.2] nunca cero ni negativo
    descripcion: Optional[str] = None
    transcripcion_voz: Optional[str] = None
    # Si el fiado corresponde a un producto real del inventario, se usa para
    # descontar stock automáticamente. Opcional: un fiado puede no estar
    # vinculado a ningún producto (no bloquea el registro).
    producto_id: Optional[UUID] = None
    cantidad: Optional[float] = Field(None, gt=0, le=10000)   # [v2.2] no se puede fiar -20 unidades
    # [v2.2] Solo en PAGO: cómo pagó (si no se envía, queda sin método como antes)
    metodo_pago: Optional[Literal["EFECTIVO", "YAPE", "PLIN", "IZIPAY", "TARJETA"]] = None
    referencia: Optional[str] = Field(None, max_length=60)


class ParteCobro(BaseModel):
    metodo: Literal["EFECTIVO", "YAPE", "PLIN", "IZIPAY", "TARJETA"]
    monto: float = Field(gt=0)
    referencia: Optional[str] = Field(None, max_length=60)


class CobroCreate(BaseModel):
    """[v2.2] Cobro de deuda con uno o varios métodos (como el pago de una venta)."""
    pagos: List[ParteCobro] = Field(min_length=1, max_length=4)
    descripcion: Optional[str] = Field(None, max_length=500)
    transcripcion_voz: Optional[str] = None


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
    metodo_pago: Optional[str] = None
    referencia: Optional[str] = None
    grupo_pago: Optional[UUID] = None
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
    # [v2.2] Producto del inventario reconocido: si no se dijo el precio, monto = precio de venta × cantidad
    producto_id: Optional[str] = None
    producto_nombre: Optional[str] = None
    cantidad: float = 1
    precio_unitario: Optional[float] = None


class VozInterpretado(BaseModel):
    items: List[ItemVoz]
    transcripcion: str
