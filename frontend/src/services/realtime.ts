/**
 * Cliente WebSocket para notificaciones en tiempo real (ver backend
 * app/websocket_handler.py y app/services/realtime_service.py).
 *
 * Se conecta una vez, al loguearse (ver authStore.ts), y se reconecta solo
 * si la conexión se cae (con backoff simple) — no depende de que el
 * usuario haga nada. Cada mensaje recibido actualiza useRealtimeStore, que
 * es lo que las pantallas escuchan para saber cuándo refrescar.
 *
 * Si EXPO_PUBLIC_WS_URL no está configurado (infraestructura de WebSocket
 * todavía no desplegada), simplemente no conecta — el resto de la app
 * sigue funcionando igual, solo sin el empujón en tiempo real (las
 * pantallas siguen cargando datos al abrirse, como antes).
 */
import { useRealtimeStore } from '../store/realtimeStore';

const WS_URL = process.env.EXPO_PUBLIC_WS_URL || '';

let socket: WebSocket | null = null;
let reconectarTimer: ReturnType<typeof setTimeout> | null = null;
let intentosReconexion = 0;
let tokenActual: string | null = null;
let cerradoManualmente = false;

const MAX_ESPERA_MS = 30_000;

function calcularEsperaReconexion(): number {
  // Backoff exponencial simple: 1s, 2s, 4s, 8s... con techo de 30s.
  const espera = Math.min(1000 * 2 ** intentosReconexion, MAX_ESPERA_MS);
  intentosReconexion += 1;
  return espera;
}

export function conectarRealtime(token: string) {
  if (!WS_URL) return; // no configurado en este entorno — no-op

  tokenActual = token;
  cerradoManualmente = false;
  _abrirConexion();
}

function _abrirConexion() {
  if (!WS_URL || !tokenActual) return;

  try {
    socket = new WebSocket(`${WS_URL}?token=${encodeURIComponent(tokenActual)}`);
  } catch (error) {
    console.warn('[realtime] No se pudo crear el WebSocket:', error);
    return;
  }

  socket.onopen = () => {
    intentosReconexion = 0;
    useRealtimeStore.getState()._setConectado(true);
  };

  socket.onmessage = (event) => {
    try {
      const mensaje = JSON.parse(event.data);
      if (mensaje?.tipo) {
        useRealtimeStore.getState()._setEvento(mensaje.tipo, mensaje.data || {});
      }
    } catch (error) {
      console.warn('[realtime] Mensaje no parseable:', error);
    }
  };

  socket.onerror = () => {
    // onclose se dispara igual después de un error — la reconexión se
    // maneja ahí, para no duplicar el intento.
  };

  socket.onclose = () => {
    useRealtimeStore.getState()._setConectado(false);
    if (cerradoManualmente) return;

    const espera = calcularEsperaReconexion();
    reconectarTimer = setTimeout(_abrirConexion, espera);
  };
}

export function desconectarRealtime() {
  cerradoManualmente = true;
  tokenActual = null;
  intentosReconexion = 0;
  if (reconectarTimer) {
    clearTimeout(reconectarTimer);
    reconectarTimer = null;
  }
  if (socket) {
    socket.close();
    socket = null;
  }
  useRealtimeStore.getState()._setConectado(false);
}
