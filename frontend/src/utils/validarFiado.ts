/**
 * [v2.2] Revisiones antes de guardar un fiado y autocompletado de productos.
 * Lógica pura (sin React) para poder probarla aparte.
 */
import { normalizarTexto, ProductoBase } from './matchProducto';

export interface ProductoCatalogo extends ProductoBase {
  precio_pendiente?: boolean;
}

/** Lo que la revisión necesita de cada ítem de la pantalla. */
export interface ItemRevision {
  indice: number;
  descripcion: string;
  monto: number;
  productoId: string | null;
  productoNombre: string | null;
  cantidad: number;
  precioUnitario: number | null;
  stockDisponible: number;
  montoAuto: boolean;
}

export interface Hallazgo { indice: number; texto: string }

export interface RevisionFiado {
  preciosDistintos: (Hallazgo & { montoSugerido: number })[];
  cantidadesRaras: Hallazgo[];
  sinStock: Hallazgo[];
}

const CANTIDAD_MAXIMA = 100;                 // más que esto en un fiado de bodega es casi siempre un error
const UNIDADES_ENTERAS = new Set(['UND', 'UNIDAD', 'CJA', 'PAQ', 'DOC']);

const soles = (n: number) => `S/${n.toFixed(2)}`;
const cant = (n: number) => (Number.isInteger(n) ? String(n) : String(Math.round(n * 1000) / 1000));

export interface EntradaIndice<T> { p: T; n: string }

/** Normaliza los nombres una sola vez (se recalcula solo cuando cambia el inventario). */
export function indexarCatalogo<T extends ProductoCatalogo>(catalogo: T[]): EntradaIndice<T>[] {
  return catalogo.filter(p => !p.precio_pendiente).map(p => ({ p, n: normalizarTexto(p.nombre) }));
}

/** Sugerencias mientras se escribe: todas las palabras escritas deben estar en el nombre. */
export function sugerirProductos<T extends ProductoCatalogo>(
  texto: string, catalogo: T[] | EntradaIndice<T>[], max = 5,
): T[] {
  const q = normalizarTexto(texto);
  if (q.length < 2) return [];
  const indice: EntradaIndice<T>[] = (catalogo.length && 'n' in (catalogo[0] as object) && 'p' in (catalogo[0] as object))
    ? catalogo as EntradaIndice<T>[]
    : indexarCatalogo(catalogo as T[]);       // sin precio de venta no se puede fiar: indexar los quita
  const palabras = q.split(' ');
  const encontrados: EntradaIndice<T>[] = [];
  for (const e of indice) {
    if (palabras.every(w => e.n.includes(w))) encontrados.push(e);
  }
  return encontrados
    .sort((a, b) => (a.n.startsWith(q) ? 0 : 1) - (b.n.startsWith(q) ? 0 : 1) || a.p.nombre.localeCompare(b.p.nombre))
    .slice(0, max)
    .map(e => e.p);
}

/** Revisa precios distintos al de inventario, cantidades inusuales y productos sin stock. */
export function revisarFiado(items: ItemRevision[], catalogo: ProductoCatalogo[]): RevisionFiado {
  const r: RevisionFiado = { preciosDistintos: [], cantidadesRaras: [], sinStock: [] };
  for (const it of items) {
    const nombre = it.productoNombre || it.descripcion || 'Producto';
    if (!it.productoId) {
      r.sinStock.push({ indice: it.indice, texto: `${nombre}: no está en tu inventario` });
      continue;
    }
    const prod = catalogo.find(p => p.id === it.productoId);
    const stock = prod ? Number(prod.stock_actual) || 0 : it.stockDisponible;
    const unidad = (prod?.unidad_venta || '').toUpperCase();

    // 1. Precio distinto al de inventario (solo si el monto lo escribió el usuario)
    if (!it.montoAuto && it.precioUnitario && it.precioUnitario > 0 && it.cantidad > 0) {
      const esperado = Math.round(it.precioUnitario * it.cantidad * 100) / 100;
      if (Math.abs(esperado - it.monto) > 0.009) {
        r.preciosDistintos.push({
          indice: it.indice, montoSugerido: esperado,
          texto: `${nombre} está a ${soles(it.precioUnitario)}; pusiste ${soles(it.monto)} por ${cant(it.cantidad)} (debería ser ${soles(esperado)})`,
        });
      }
    }

    // 2. Cantidades que no se parecen a lo que hay (por voz o por teclado)
    const motivos: string[] = [];
    if (it.cantidad > 0) {   // cero o negativa ya se bloquea antes de llegar aquí
      if (it.cantidad > CANTIDAD_MAXIMA) motivos.push(`más de ${CANTIDAD_MAXIMA}`);
      if (UNIDADES_ENTERAS.has(unidad) && !Number.isInteger(it.cantidad)) motivos.push('se vende por unidad entera');
      if (stock > 0 && it.cantidad > stock * 3 && it.cantidad - stock >= 10) motivos.push(`muy por encima del stock (${cant(stock)})`);
    }
    if (motivos.length) r.cantidadesRaras.push({ indice: it.indice, texto: `${cant(it.cantidad)} × ${nombre}: ${motivos.join(', ')}` });

    // 3. Sin stock suficiente
    if (it.cantidad > 0 && stock < it.cantidad) {
      r.sinStock.push({
        indice: it.indice,
        texto: stock <= 0 ? `${nombre}: sin stock` : `${nombre}: solo hay ${cant(stock)} (pides ${cant(it.cantidad)})`,
      });
    }
  }
  return r;
}
