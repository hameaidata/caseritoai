/**
 * [v2.2] Filtros para campos numéricos. Algunos teclados de Android dejan escribir
 * letras, signos o el menos aunque el campo sea numérico: estos filtros los quitan
 * mientras se escribe.
 */

/** Montos, precios y cantidades: cifras y un solo punto decimal ("2,5" → "2.5", "-20" → "20"). */
export function soloDecimal(v: string): string {
  const limpio = (v || '').replace(/,/g, '.').replace(/[^0-9.]/g, '');
  const [entero, ...resto] = limpio.split('.');
  return resto.length ? `${entero}.${resto.join('')}` : entero;
}

/** Días, dispositivos, minutos, cupos: solo cifras. */
export function soloEntero(v: string): string {
  return (v || '').replace(/[^0-9]/g, '');
}
