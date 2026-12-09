/**
 * [v2.1] Número fiscal del negocio por país (igual que el backend,
 * app/services/identidad_fiscal.py). Perú por defecto.
 *   PE RUC 11 dígitos + control módulo 11 · CL RUT + dígito verificador (0-9 o K)
 *   CO NIT + dígito de verificación (pesos primos) · BO NIT 7-13 dígitos con código de tipo
 * El backend vuelve a validar y además exige que sea único dentro del país.
 */
export type CodigoPais = 'PE' | 'CL' | 'BO' | 'CO';

export const PAISES: { codigo: CodigoPais; nombre: string; etiqueta: string; ejemplo: string }[] = [
  { codigo: 'PE', nombre: 'Perú', etiqueta: 'RUC', ejemplo: '20xxxxxxxxx o 10xxxxxxxxx' },
  { codigo: 'CL', nombre: 'Chile', etiqueta: 'RUT', ejemplo: '76.123.456-K' },
  { codigo: 'BO', nombre: 'Bolivia', etiqueta: 'NIT', ejemplo: '1020703023' },
  { codigo: 'CO', nombre: 'Colombia', etiqueta: 'NIT', ejemplo: '900.123.456-7' },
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

function cl(v: string): Resultado {
  const m = v.toUpperCase().replace(/[\s.]/g, '').match(/^(\d{7,8})-?([\dK])$/);
  if (!m) return { error: 'El RUT debe tener 7 u 8 dígitos y su dígito verificador (ej. 76.123.456-K)' };
  const [, cuerpo, dv] = m;
  const suma = cuerpo.split('').reverse().reduce((a, d, i) => a + Number(d) * (2 + (i % 6)), 0);
  const r = 11 - (suma % 11);
  const esperado = r === 11 ? '0' : r === 10 ? 'K' : String(r);
  if (dv !== esperado) return { error: 'El RUT no es válido: revisa el dígito verificador' };
  return { numero: `${Number(cuerpo)}-${dv}`, tipo: Number(cuerpo) >= 50_000_000 ? 'Persona jurídica' : 'Persona natural' };
}

function co(v: string): Resultado {
  const m = v.replace(/[\s.]/g, '').match(/^(\d{6,15})-?(\d)$/);
  if (!m) return { error: 'El NIT debe incluir su dígito de verificación (ej. 900.123.456-7)' };
  const [, cuerpo, dv] = m;
  const pesos = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71];
  const s = cuerpo.split('').reverse().reduce((a, d, i) => a + Number(d) * pesos[i], 0) % 11;
  const esperado = s === 0 || s === 1 ? s : 11 - s;
  if (Number(dv) !== esperado) return { error: 'El NIT no es válido: revisa el dígito de verificación' };
  const c = String(Number(cuerpo));
  return { numero: `${c}-${dv}`, tipo: c.length === 9 && '89'.includes(c[0]) ? 'Persona jurídica' : 'Persona natural' };
}

function bo(v: string): Resultado {
  const nit = v.replace(/[\s.-]/g, '');
  const tipos: Record<string, string> = { '01': 'Persona natural', '02': 'Persona jurídica', '03': 'Empresa unipersonal', '04': 'Persona natural extranjera' };
  if (!/^\d{7,13}$/.test(nit)) return { error: 'El NIT de Bolivia debe tener entre 7 y 13 dígitos' };
  const tipo = tipos[nit.slice(-3, -1)];
  if (!tipo) return { error: 'El NIT no es válido: revisa que esté bien escrito' };
  return { numero: nit, tipo };
}

const VALIDADORES: Record<CodigoPais, (v: string) => Resultado> = { PE: pe, CL: cl, BO: bo, CO: co };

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
