/**
 * Emparejamiento difuso de productos — usado para vincular lo dictado por voz
 * (en ventas y en fiados) contra el catálogo real de inventario.
 * Tolera acentos, mayúsculas, plurales/singulares y coincidencias parciales
 * por palabra clave. No requiere que el nombre dicho coincida exacto con el
 * nombre guardado en inventario.
 */

export interface ProductoBase {
  id: string;
  nombre: string;
  precio_venta: number;
  stock_actual: number;
  unidad_venta: string;
}

const MAPA_ACENTOS: Record<string, string> = {
  á: 'a', é: 'e', í: 'i', ó: 'o', ú: 'u', ñ: 'n',
  Á: 'a', É: 'e', Í: 'i', Ó: 'o', Ú: 'u', Ñ: 'n',
};

const PALABRAS_VACIAS = new Set([
  'de', 'la', 'el', 'los', 'las', 'un', 'una', 'unos', 'unas', 'y', 'con', 'del', 'para',
]);

export function normalizarTexto(texto: string): string {
  return texto
    .toLowerCase()
    .split('')
    .map(c => MAPA_ACENTOS[c] ?? c)
    .join('')
    .replace(/[^a-z0-9\s]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

/** Busca el mejor match de `nombreBuscado` dentro de `catalogo`. Devuelve null si no hay match razonable. */
export function emparejarProducto<T extends ProductoBase>(nombreBuscado: string, catalogo: T[]): T | null {
  const query = normalizarTexto(nombreBuscado);
  if (!query || catalogo.length === 0) return null;

  const tokensQuery = query.split(' ').filter(t => t.length >= 3 && !PALABRAS_VACIAS.has(t));

  let mejor: T | null = null;
  let mejorScore = 0;

  for (const p of catalogo) {
    const nombre = normalizarTexto(p.nombre);
    let score = 0;

    if (nombre === query) {
      score = 100;
    } else if (nombre.startsWith(query) || query.startsWith(nombre)) {
      score = 80;
    } else if (nombre.includes(query)) {
      score = 60;
    } else if (tokensQuery.length > 0) {
      const coincidencias = tokensQuery.filter(t => nombre.includes(t)).length;
      if (coincidencias > 0) {
        score = 30 + (coincidencias / tokensQuery.length) * 20;
      }
    }

    // Desempate: preferir mayor stock ante score igual
    if (score > mejorScore || (score === mejorScore && score > 0 && p.stock_actual > (mejor?.stock_actual ?? 0))) {
      mejorScore = score;
      mejor = p;
    }
  }

  return mejorScore >= 30 ? mejor : null;
}
