/** [v2.2] Compras a proveedores y cuentas por pagar (mismos nombres que el backend). */
export type EstadoCompra = 'PENDIENTE' | 'PARCIAL' | 'PAGADA' | 'VENCIDA';
export type Origen = 'MANUAL' | 'EXCEL' | 'VOZ' | 'XML' | 'DOCUMENTO';

export interface Catalogos {
  pais: string; nombre_pais: string; etiqueta_id: string;
  impuesto: string; tasa_impuesto: number; moneda: string; simbolo: string; decimales: number;
  monedas: string[];
  comprobantes: { codigo: string; nombre: string; credito_fiscal: boolean }[];
  medios_pago: string[];
}

export interface ProveedorRef { ruc?: string | null; nombre: string; direccion?: string | null }

export interface LineaCompra {
  producto_id?: string | null;
  codigo_proveedor?: string | null;
  descripcion: string;
  presentacion?: string | null;
  cantidad: number;
  factor?: number | null;
  costo_unitario: number;
  subtotal?: number | null;
}

export interface BorradorCompra {
  proveedor_id?: string | null;
  proveedor?: ProveedorRef | null;
  proveedor_encontrado?: boolean;
  tipo_comprobante: string;
  serie?: string | null;
  numero?: string | null;
  fecha_emision?: string | null;
  moneda?: string | null;
  tipo_cambio?: number | null;
  condicion: 'CONTADO' | 'CREDITO';
  fecha_vencimiento?: string | null;
  total?: number | null;
  impuesto?: number | null;
  medio_pago?: string | null;
  numero_operacion?: string | null;
  descripcion?: string | null;
  origen: Origen;
  transcripcion_voz?: string | null;
  lineas: LineaCompra[];
  avisos?: string[];
  ya_registrada_id?: string | null;
}

export interface LineaResponse {
  id: string; producto_id: string | null; producto_nombre: string | null; codigo_proveedor: string | null;
  descripcion: string; presentacion: string | null; cantidad: number; factor: number; cantidad_stock: number;
  costo_unitario: number; subtotal: number; por_asociar: boolean;
}

export interface Aplicacion { pago_id: string; compra_id: string; monto: number; fecha: string | null; medio_pago: string | null; comprobante: string | null }

export interface Compra {
  id: string; proveedor_id: string; proveedor_nombre: string; proveedor_ruc: string | null;
  tipo_comprobante: string | null; comprobante: string; serie: string | null; numero: string | null;
  fecha_emision: string | null; fecha_vencimiento: string | null; condicion: string | null;
  moneda: string | null; tipo_cambio: number | null; monto_moneda: number | null;
  total: number; subtotal: number | null; impuesto: number | null; pagado: number; saldo: number;
  estado: EstadoCompra; dias_para_vencer: number | null; descripcion: string | null; origen: string | null;
  lineas_por_asociar: number; lineas: LineaResponse[]; pagos: Aplicacion[]; created_at: string;
}

export interface Pago {
  id: string; proveedor_id: string; monto: number; fecha: string | null; medio_pago: string | null;
  numero_operacion: string | null; descripcion: string | null; aplicaciones: Aplicacion[];
  sin_aplicar: number; saldo_proveedor: number;
}

export interface ResumenProveedor {
  proveedor_id: string; nombre: string; ruc: string | null; deuda: number; vencido: number;
  por_vencer_7d: number; comprobantes_pendientes: number; proximo_vencimiento: string | null;
}

export interface AlertaPago {
  compra_id: string; proveedor_id: string; proveedor_nombre: string; comprobante: string;
  saldo: number; fecha_vencimiento: string; dias: number; tipo: 'VENCIDA' | 'POR_VENCER';
}

export interface CuentasPorPagar {
  moneda: string; simbolo: string; deuda_total: number; vencido_total: number; por_vencer_total: number;
  proveedores: ResumenProveedor[]; alertas: AlertaPago[];
}

export interface MovimientoEstadoCuenta {
  fecha: string | null; tipo: 'COMPRA' | 'PAGO'; id: string; documento: string; detalle: string | null;
  cargo: number; abono: number; saldo: number; registrado: string; estado: string | null;
}

export interface EstadoCuenta {
  proveedor_id: string; proveedor_nombre: string; proveedor_ruc: string | null; etiqueta_id: string;
  moneda: string; simbolo: string; desde: string | null; hasta: string | null; saldo_inicial: number;
  total_compras: number; total_pagos: number; saldo_final: number; movimientos: MovimientoEstadoCuenta[];
}

export interface PagoBorrador {
  proveedor_id?: string | null; proveedor?: ProveedorRef | null; monto: number; fecha?: string | null;
  medio_pago: string; numero_operacion?: string | null; serie?: string | null; numero?: string | null;
  descripcion?: string | null;
}

export interface PrevisualizacionExcel {
  compras: BorradorCompra[];
  pagos: PagoBorrador[];
  errores: { hoja: string; fila: number; error: string }[];
}

export interface ResultadoLote { creadas: number; pagos: number; omitidas: string[]; errores: string[] }

export interface ServicioDocumentos {
  activo: boolean; cupo_mensual: number; usados_mes: number; disponibles: number;
  solicitado_at: string | null; xml_gratis: boolean;
}

export interface CostoProveedor {
  proveedor_id: string; proveedor_nombre: string; codigo_proveedor: string | null;
  ultimo_costo: number | null; ultima_compra: string | null; mas_barato: boolean;
}
