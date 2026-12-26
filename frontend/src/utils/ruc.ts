/**
 * [v2.1] RUC del negocio (igual que el backend, app/services/identidad_fiscal.py).
 * [v2.2] Por ahora CaseritoAI es solo para Perú: RUC de 11 dígitos + control módulo 11.
 * El backend vuelve a validar y además exige que sea único.
 */
export type CodigoPais = 'PE';

export const PAISES: { codigo: CodigoPais; nombre: string; etiqueta: string; ejemplo: string }[] = [
  { codigo: 'PE', nombre: 'Perú', etiqueta: 'RUC', ejemplo: '20xxxxxxxxx o 10xxxxxxxxx' },
];
export const PAIS_POR_DEFECTO: CodigoPais = 'PE';
export const etiquetaId = (pais: string = PAIS_POR_DEFECTO) =>
  PAISES.find((p) => p.codigo === pais)?.etiqueta ?? 'RUC';

type Resultado = { error: string } | { numero: string; tipo: string };

function pe(v: string): Resultado {
  const ruc = v.replace(/[\s.-]/g, '');
  const tipos: Record<string, string> = { '20': 'Persona jurídica', '10': 'Persona natural', '15': 'Persona natural', '17': 'Persona natural', '16': 'Otros' };
  if (!/^\d{11}$/.test(ruc)) return { error: 'El RUC debe tener 11 dígitos' };
  if (!tipos[ruc.slice(0, 2)]) return { error: 'El RUC debe empezar con 20 (empresa) o 10 (persona natural)' };
  const pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2];
  let r = 11 - (pesos.reduce((a, p, i) => a + p * Number(ruc[i]), 0) % 11);
  if (r === 10) r = 0;
  if (r === 11) r = 1;
  if (r !== Number(ruc[10])) return { error: 'El RUC no es válido: revisa que esté bien escrito' };
  return { numero: ruc, tipo: tipos[ruc.slice(0, 2)] };
}

const VALIDADORES: Record<CodigoPais, (v: string) => Resultado> = { PE: pe };

export function validarIdFiscal(v: string, pais: CodigoPais = PAIS_POR_DEFECTO): Resultado {
  return VALIDADORES[pais]((v || '').trim());
}
export const errorRuc = (v: string, pais: CodigoPais = PAIS_POR_DEFECTO): string | null => {
  const r = validarIdFiscal(v, pais);
  return 'error' in r ? r.error : null;
};
export const tipoRuc = (v: string, pais: CodigoPais = PAIS_POR_DEFECTO): string | null => {
  const r = validarIdFiscal(v, pais);
  return 'error' in r ? null : r.tipo;
};
export const limpiarRuc = (v: string) => (v || '').trim();
