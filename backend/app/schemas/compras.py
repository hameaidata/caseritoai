"""[v2.2] Compras a proveedores: comprobante, líneas, pagos y cuentas por pagar."""
from datetime import date, datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

Origen = Literal["MANUAL", "EXCEL", "VOZ", "XML", "DOCUMENTO"]
# [v2.2] Qué pasa con cada línea en el inventario
Destino = Literal["INVENTARIO", "NUEVO", "YA_INGRESADO", "NO_INVENTARIO", "PENDIENTE"]


class ProveedorRef(BaseModel):
    """Proveedor por su RUC/RUT/NIT: si no existe en el negocio, se crea."""
    ruc: Optional[str] = None
    nombre: str = Field(min_length=1, max_length=200)
    direccion: Optional[str] = None


class LineaCompra(BaseModel):
    producto_id: Optional[UUID] = None            # None = "por asociar" (no mueve stock)
    codigo_proveedor: Optional[str] = Field(None, max_length=50)
    descripcion: str = Field(min_length=1, max_length=300)
    presentacion: Optional[str] = Field(None, max_length=50)
    cantidad: float = Field(gt=0)                 # en la unidad en que llegó
    # Unidades de venta por cada unidad comprada (1 si ya vienen en unidades).
    # Si no se indica, se usa el factor de compra del producto.
    factor: Optional[float] = Field(None, gt=0)
    costo_unitario: float = Field(ge=0)           # por unidad comprada, en la moneda del comprobante
    subtotal: Optional[float] = Field(None, ge=0)
    # [v2.2] None = INVENTARIO si hay producto, si no PENDIENTE
    destino: Optional[Destino] = None
    precio_venta: Optional[float] = Field(None, gt=0)   # por unidad de venta; lo pone el administrador
    nombre_producto: Optional[str] = Field(None, max_length=200)  # para NUEVO (por defecto, la descripción)
    # Solo informativo (lo llena la revisión del borrador; se ignora al guardar)
    producto_nombre: Optional[str] = None
    precio_venta_actual: Optional[float] = None
    costo_actual: Optional[float] = None
    unidad_venta: Optional[str] = None


class CompraCreate(BaseModel):
    proveedor_id: Optional[UUID] = None
    proveedor: Optional[ProveedorRef] = None
    tipo_comprobante: str = "BOLETA"
    serie: Optional[str] = Field(None, max_length=10)
    numero: Optional[str] = Field(None, max_length=20)
    fecha_emision: Optional[date] = None
    moneda: Optional[str] = None                  # None = la del país del negocio
    tipo_cambio: Optional[float] = Field(None, gt=0)
    condicion: Literal["CONTADO", "CREDITO"] = "CONTADO"
    fecha_vencimiento: Optional[date] = None
    total: Optional[float] = Field(None, gt=0)    # None = suma de las líneas
    con_impuesto: Optional[bool] = None           # None = según el tipo (factura sí)
    impuesto: Optional[float] = Field(None, ge=0) # monto del IGV/IVA si viene en el comprobante
    medio_pago: Optional[str] = None              # para CONTADO
    numero_operacion: Optional[str] = Field(None, max_length=50)
    descripcion: Optional[str] = Field(None, max_length=500)
    origen: Origen = "MANUAL"
    transcripcion_voz: Optional[str] = None
    lineas: list[LineaCompra] = []

    @field_validator("tipo_comprobante")
    @classmethod
    def _tipo(cls, v):
        return (v or "OTRO").strip().upper()


class PagoCreate(BaseModel):
    proveedor_id: UUID
    monto: float = Field(gt=0)                     # en la moneda del país
    fecha: Optional[date] = None
    medio_pago: str = "EFECTIVO"
    numero_operacion: Optional[str] = Field(None, max_length=50)
    compra_id: Optional[UUID] = None               # None = a las compras más antiguas (FIFO)
    descripcion: Optional[str] = Field(None, max_length=500)


class AsociarLinea(BaseModel):
    """[v2.2] Resolver una línea pendiente: a un producto (INVENTARIO o YA_INGRESADO),
    crear el producto (NUEVO) o sacarla del inventario (NO_INVENTARIO)."""
    destino: Destino = "INVENTARIO"
    producto_id: Optional[UUID] = None
    factor: Optional[float] = Field(None, gt=0)
    precio_venta: Optional[float] = Field(None, gt=0)
    nombre_producto: Optional[str] = Field(None, max_length=200)


class AgregarLineas(BaseModel):
    lineas: list[LineaCompra] = Field(min_length=1)


class EstadoInventarioRequest(BaseModel):
    estado: Literal["NO_APLICA", "PENDIENTE"]


class ConfigCompras(BaseModel):
    alerta_perdida: bool = True
    productos_nuevos: Literal["BLOQUEADOS", "PREGUNTAR"] = "BLOQUEADOS"
    pedir_precio: bool = True


class Pendientes(BaseModel):
    compras_sin_productos: int
    productos_sin_precio: int
    productos_por_revisar: int
    pagos_vencidos: int
    pagos_por_vencer: int


class LineaResponse(BaseModel):
    id: UUID
    producto_id: Optional[UUID]
    producto_nombre: Optional[str] = None
    codigo_proveedor: Optional[str]
    descripcion: str
    presentacion: Optional[str]
    cantidad: float
    factor: float
    cantidad_stock: float
    costo_unitario: float
    subtotal: float
    por_asociar: bool
    destino: Optional[str] = None
    costo_por_unidad: Optional[float] = None      # costo por unidad de venta
    precio_venta: Optional[float] = None          # precio actual del producto
    producto_bloqueado: bool = False
    a_perdida: bool = False


class AplicacionResponse(BaseModel):
    pago_id: UUID
    compra_id: UUID
    monto: float
    fecha: Optional[date] = None
    medio_pago: Optional[str] = None
    comprobante: Optional[str] = None


class CompraResponse(BaseModel):
    id: UUID
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_ruc: Optional[str]
    tipo_comprobante: Optional[str]
    comprobante: str                              # "BO02-1929" o "Sin comprobante"
    serie: Optional[str]
    numero: Optional[str]
    fecha_emision: Optional[date]
    fecha_vencimiento: Optional[date]
    condicion: Optional[str]
    moneda: Optional[str]
    tipo_cambio: Optional[float]
    monto_moneda: Optional[float]
    total: float                                  # en la moneda del país
    subtotal: Optional[float]
    impuesto: Optional[float]
    pagado: float
    saldo: float
    estado: Literal["PENDIENTE", "PARCIAL", "PAGADA", "VENCIDA"]
    dias_para_vencer: Optional[int]
    descripcion: Optional[str]
    origen: Optional[str]
    lineas_por_asociar: int = 0
    inventario_estado: Optional[str] = None       # COMPLETO | PENDIENTE | NO_APLICA
    productos_sin_precio: int = 0
    lineas: list[LineaResponse] = []
    pagos: list[AplicacionResponse] = []
    created_at: datetime


class PagoResponse(BaseModel):
    id: UUID
    proveedor_id: UUID
    monto: float
    fecha: Optional[date]
    medio_pago: Optional[str]
    numero_operacion: Optional[str]
    descripcion: Optional[str]
    aplicaciones: list[AplicacionResponse] = []
    sin_aplicar: float = 0
    saldo_proveedor: float


class ResumenProveedor(BaseModel):
    proveedor_id: UUID
    nombre: str
    ruc: Optional[str]
    deuda: float
    vencido: float
    por_vencer_7d: float
    comprobantes_pendientes: int
    proximo_vencimiento: Optional[date]


class AlertaPago(BaseModel):
    compra_id: UUID
    proveedor_id: UUID
    proveedor_nombre: str
    comprobante: str
    saldo: float
    fecha_vencimiento: date
    dias: int                                     # negativo = vencida hace N días
    tipo: Literal["VENCIDA", "POR_VENCER"]


class CuentasPorPagar(BaseModel):
    moneda: str
    simbolo: str
    deuda_total: float
    vencido_total: float
    por_vencer_total: float
    proveedores: list[ResumenProveedor]
    alertas: list[AlertaPago]


class MovimientoEstadoCuenta(BaseModel):
    fecha: Optional[date]
    tipo: Literal["COMPRA", "PAGO"]
    id: UUID
    documento: str
    detalle: Optional[str]
    cargo: float
    abono: float
    saldo: float
    registrado: datetime
    estado: Optional[str] = None


class EstadoCuenta(BaseModel):
    proveedor_id: UUID
    proveedor_nombre: str
    proveedor_ruc: Optional[str]
    etiqueta_id: str
    moneda: str
    simbolo: str
    desde: Optional[date]
    hasta: Optional[date]
    saldo_inicial: float
    total_compras: float
    total_pagos: float
    saldo_final: float
    movimientos: list[MovimientoEstadoCuenta]


class BorradorCompra(BaseModel):
    """Lo que entiende el Excel, la voz o la lectura de un documento: llena el
    formulario de "Revisar y confirmar" (nada se guarda todavía)."""
    proveedor_id: Optional[UUID] = None
    proveedor: Optional[ProveedorRef] = None
    proveedor_encontrado: bool = False
    tipo_comprobante: str = "BOLETA"
    serie: Optional[str] = None
    numero: Optional[str] = None
    fecha_emision: Optional[date] = None
    moneda: Optional[str] = None
    tipo_cambio: Optional[float] = None
    condicion: Literal["CONTADO", "CREDITO"] = "CONTADO"
    fecha_vencimiento: Optional[date] = None
    total: Optional[float] = None
    impuesto: Optional[float] = None
    medio_pago: Optional[str] = None
    descripcion: Optional[str] = None
    origen: Origen = "MANUAL"
    transcripcion_voz: Optional[str] = None
    lineas: list[LineaCompra] = []
    avisos: list[str] = []
    ya_registrada_id: Optional[UUID] = None       # mismo comprobante ya guardado


class PagoBorrador(BaseModel):
    """Pago leído del Excel: el proveedor puede ser uno nuevo del mismo archivo."""
    proveedor_id: Optional[UUID] = None
    proveedor: Optional[ProveedorRef] = None
    monto: float = Field(gt=0)
    fecha: Optional[date] = None
    medio_pago: str = "EFECTIVO"
    numero_operacion: Optional[str] = None
    serie: Optional[str] = None                   # comprobante al que se aplica (opcional)
    numero: Optional[str] = None
    descripcion: Optional[str] = None


class LoteCompras(BaseModel):
    compras: list[CompraCreate] = []
    pagos: list[PagoBorrador] = []


class FilaError(BaseModel):
    hoja: str
    fila: int
    error: str


class PrevisualizacionExcel(BaseModel):
    compras: list[BorradorCompra]
    pagos: list[PagoBorrador] = []
    errores: list[FilaError] = []


class ResultadoLote(BaseModel):
    creadas: int
    pagos: int
    omitidas: list[str] = []                      # ya registradas
    errores: list[str] = []


class ServicioDocumentos(BaseModel):
    activo: bool
    cupo_mensual: int
    usados_mes: int
    disponibles: int
    solicitado_at: Optional[datetime] = None
    xml_gratis: bool = True


class CostoProveedor(BaseModel):
    proveedor_id: UUID
    proveedor_nombre: str
    codigo_proveedor: Optional[str]
    ultimo_costo: Optional[float]
    ultima_compra: Optional[date]
    mas_barato: bool = False
