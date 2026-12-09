/**
 * [v2.2] Borrador de compra compartido entre pantallas: la voz, el XML/foto o una
 * fila del Excel lo llenan y "Nueva compra" lo muestra para revisar y confirmar.
 */
import { create } from 'zustand';
import type { BorradorCompra } from '../types/compras';

interface Estado {
  borrador: BorradorCompra | null;
  poner: (b: BorradorCompra) => void;
  tomar: () => BorradorCompra | null;
}

export const useCompraBorrador = create<Estado>((set, get) => ({
  borrador: null,
  poner: (b) => set({ borrador: b }),
  tomar: () => {
    const b = get().borrador;
    set({ borrador: null });
    return b;
  },
}));
