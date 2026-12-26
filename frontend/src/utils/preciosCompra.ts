/**
 * [v2.2] Cálculos para el registro de compras: costo por unidad, margen y precio
 * de venta sugerido. Lógica pura (sin React) para poder probarla aparte.
 */

/** Redondea hacia arriba a 10 céntimos (S/ 2.43 → 2.50). */
export const redondearPrecio = (n: number) => Math.ceil(Math.round(n * 1000) / 100 - 1e-9) / 10;

/** Margen sobre el precio de venta, en %. null si no se puede calcular. */
export function margen(precio: number | null | undefined, costo: number | null | undefined): number | null {
  if (!precio || precio <= 0 || costo === null || costo === undefined) return null;
  return Math.round(((precio - costo) / precio) * 100);
}

/**
 * Precio sugerido con el costo nuevo: mantiene el margen que ya tenía el producto
 * (precio actual / costo anterior). Sin historia, 25 % sobre el costo.
 */
export function precioSugerido(costoNuevo: number, precioActual?: number | null, costoAnterior?: number | null): number | null {
  if (!(costoNuevo > 0)) return precioActual && precioActual > 0 ? precioActual : null;
  if (precioActual && precioActual > 0 && costoAnterior && costoAnterior > 0 && precioActual > costoAnterior) {
    return redondearPrecio(precioActual * (costoNuevo / costoAnterior));
  }
  return redondearPrecio(costoNuevo * 1.25);
}

export interface Presentacion { valor: string; texto: string; factor: number | null; plural: string }

/** Cómo llega la mercadería. factor null = preguntar cuántas unidades trae. */
export const PRESENTACIONES: Presentacion[] = [
  { valor: '', texto: 'Por unidad', factor: 1, plural: 'unidades' },
  { valor: 'CAJA', texto: 'Caja', factor: null, plural: 'cajas' },
  { valor: 'PAQUETE', texto: 'Paquete', factor: null, plural: 'paquetes' },
  { valor: 'DOCENA', texto: 'Docena', factor: 12, plural: 'docenas' },
  { valor: 'SACO', texto: 'Saco', factor: null, plural: 'sacos' },
  { valor: 'KG', texto: 'Por kilo', factor: 1, plural: 'kilos' },
];

/** "CAJA", "1 CAJA", "cja" → la presentación conocida (o null). */
export function presentacionDe(texto: string | null | undefined): Presentacion | null {
  const t = (texto || '').toUpperCase().replace(/[^A-Z]/g, '');
  if (!t) return PRESENTACIONES[0];
  if (t.startsWith('UND') || t.startsWith('UNID')) return PRESENTACIONES[0];
  if (t.startsWith('CAJ') || t === 'CJA' || t === 'CJ') return PRESENTACIONES[1];
  if (t.startsWith('PAQ') || t === 'PQT' || t.startsWith('FARD') || t.startsWith('PACK') || t.startsWith('SIXPACK')) return PRESENTACIONES[2];
  if (t.startsWith('DOC')) return PRESENTACIONES[3];
  if (t.startsWith('SAC') || t.startsWith('BOL')) return PRESENTACIONES[4];
  if (t === 'KG' || t.startsWith('KILO')) return PRESENTACIONES[5];
  return null;
}

/** Nombre en plural para las preguntas ("¿Cuántas cajas llegaron?"). */
export const pluralDe = (presentacion: string | null | undefined) =>
  presentacionDe(presentacion)?.plural ?? (presentacion ? presentacion.toLowerCase() : 'unidades');
