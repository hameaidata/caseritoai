/**
 * [v2.1] Validación del RUC peruano en la app (igual que el backend,
 * app/services/identidad_fiscal.py): 11 dígitos, prefijo de tipo y dígito de
 * control módulo 11. El backend vuelve a validar y además exige que sea único.
 */
const PESOS = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2];
const TIPOS: Record<string, string> = {
  '20': 'Persona jurídica',
  '10': 'Persona natural',
  '15': 'Persona natural',
  '17': 'Persona natural',
  '16': 'Otros',
};

export const limpiarRuc = (v: string) => (v || '').replace(/[\s.-]/g, '');

export function errorRuc(v: string): string | null {
  const ruc = limpiarRuc(v);
  if (!/^\d{11}$/.test(ruc)) return 'El RUC debe tener 11 dígitos';
  if (!TIPOS[ruc.slice(0, 2)]) return 'El RUC debe empezar con 20 (empresa) o 10 (persona natural)';
  const suma = PESOS.reduce((acc, p, i) => acc + p * Number(ruc[i]), 0);
  let dv = 11 - (suma % 11);
  if (dv === 10) dv = 0;
  if (dv === 11) dv = 1;
  if (dv !== Number(ruc[10])) return 'El RUC no es válido: revisa que esté bien escrito';
  return null;
}

export const tipoRuc = (v: string): string | null =>
  errorRuc(v) ? null : TIPOS[limpiarRuc(v).slice(0, 2)];
