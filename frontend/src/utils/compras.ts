/** [v2.2] Utilidades de compras: fechas dd/mm/aaaa ↔ ISO, montos y estados. */
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import { Colors } from '../theme';
import type { Catalogos, EstadoCompra } from '../types/compras';

export const hoyISO = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

export const sumarDias = (iso: string, dias: number) => {
  const [y, m, d] = iso.split('-').map(Number);
  const f = new Date(y, m - 1, d + dias);
  return `${f.getFullYear()}-${String(f.getMonth() + 1).padStart(2, '0')}-${String(f.getDate()).padStart(2, '0')}`;
};

/** "2026-12-09" → "09/12/2026" */
export const isoAFecha = (iso?: string | null) => {
  if (!iso) return '';
  const [y, m, d] = iso.slice(0, 10).split('-');
  return `${d}/${m}/${y}`;
};

/** "9/12/26" o "09/12/2026" → "2026-12-09"; null si no es una fecha válida */
export const fechaAISO = (txt: string): string | null => {
  const m = (txt || '').trim().match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})$/);
  if (!m) return null;
  const d = Number(m[1]); const mes = Number(m[2]); let y = Number(m[3]);
  if (y < 100) y += 2000;
  const f = new Date(y, mes - 1, d);
  if (f.getFullYear() !== y || f.getMonth() !== mes - 1 || f.getDate() !== d) return null;
  return `${y}-${String(mes).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
};

/** Acepta "1.234,56", "1,234.56", "12,5" o "12.5" */
export const aNumero = (txt: string | number | null | undefined): number | null => {
  if (txt === null || txt === undefined) return null;
  if (typeof txt === 'number') return Number.isFinite(txt) ? txt : null;
  let s = txt.replace(/[^\d,.-]/g, '');
  if (!s) return null;
  if (s.includes(',') && s.includes('.')) s = s.lastIndexOf(',') > s.lastIndexOf('.') ? s.replace(/\./g, '').replace(',', '.') : s.replace(/,/g, '');
  else if (s.includes(',')) s = s.replace(',', '.');
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
};

export const dinero = (n: number | null | undefined, cat?: Pick<Catalogos, 'simbolo' | 'decimales'> | null, moneda?: string | null) => {
  const dec = moneda === 'USD' ? 2 : (cat?.decimales ?? 2);
  const simbolo = moneda === 'USD' ? 'US$' : (cat?.simbolo ?? 'S/');
  const v = Number(n || 0).toLocaleString('es-PE', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  return `${simbolo} ${v}`;
};

export const ESTADO_COMPRA: Record<EstadoCompra, { texto: string; color: string }> = {
  PENDIENTE: { texto: 'Pendiente', color: Colors.warning },
  PARCIAL: { texto: 'Pago parcial', color: Colors.primary },
  PAGADA: { texto: 'Pagada', color: Colors.secondary },
  VENCIDA: { texto: 'Vencida', color: Colors.danger },
};

export const nombreMedio = (m?: string | null) => {
  const t: Record<string, string> = {
    EFECTIVO: 'Efectivo', YAPE: 'Yape', PLIN: 'Plin', TRANSFERENCIA: 'Transferencia', TARJETA: 'Tarjeta',
    CHEQUE: 'Cheque', QR: 'QR', NEQUI: 'Nequi', DAVIPLATA: 'Daviplata', NOTA_CREDITO: 'Nota de crédito', OTRO: 'Otro',
  };
  return t[m || ''] || (m ? m.charAt(0) + m.slice(1).toLowerCase() : '—');
};

export const textoVencimiento = (dias: number | null | undefined) => {
  if (dias === null || dias === undefined) return 'Sin fecha de vencimiento';
  if (dias < 0) return `Venció hace ${-dias} día${dias === -1 ? '' : 's'}`;
  if (dias === 0) return 'Vence hoy';
  return `Vence en ${dias} día${dias === 1 ? '' : 's'}`;
};

/** Guarda un archivo que llegó como blob (axios responseType: 'blob') y abre "Compartir". */
export const compartirArchivo = (blob: Blob, nombre: string, mime: string) =>
  new Promise<void>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('No se pudo leer el archivo'));
    reader.onloadend = async () => {
      try {
        const base64 = String(reader.result).split(',')[1];
        const ruta = `${FileSystem.cacheDirectory}${nombre}`;
        await FileSystem.writeAsStringAsync(ruta, base64, { encoding: FileSystem.EncodingType.Base64 });
        if (!(await Sharing.isAvailableAsync())) throw new Error('Compartir no está disponible en este celular');
        await Sharing.shareAsync(ruta, { mimeType: mime });
        resolve();
      } catch (e) { reject(e); }
    };
    reader.readAsDataURL(blob);
  });

export const MIME_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
