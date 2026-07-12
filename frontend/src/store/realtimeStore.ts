/**
 * Estado del último evento recibido por WebSocket (ver ../services/realtime.ts).
 * Las pantallas se suscriben a `ultimoEvento` y refrescan sus datos cuando
 * cambia — así "se ve en todos los dispositivos sin hacer refresh", sin
 * que cada pantalla tenga que manejar su propia conexión.
 */
import { create } from 'zustand';

export interface EventoRealtime {
  tipo: string;
  data: Record<string, any>;
  recibidoEn: number; // Date.now() — cambia siempre, aunque el tipo se repita
}

interface RealtimeState {
  conectado: boolean;
  ultimoEvento: EventoRealtime | null;
  _setConectado: (valor: boolean) => void;
  _setEvento: (tipo: string, data: Record<string, any>) => void;
}

export const useRealtimeStore = create<RealtimeState>((set) => ({
  conectado: false,
  ultimoEvento: null,
  _setConectado: (valor) => set({ conectado: valor }),
  _setEvento: (tipo, data) => set({ ultimoEvento: { tipo, data, recibidoEn: Date.now() } }),
}));
