import { NativeModules, Platform } from 'react-native';

/**
 * Envoltorio seguro sobre el modulo nativo RecreateActivity (Android, ver
 * RecreateActivityModule.kt para el detalle completo del motivo).
 *
 * Resumen: se confirmo con volcados de hilos reales (via "adb bugreport"
 * durante el cuelgue) que, al volver de segundo plano, la Activity a veces
 * queda marcada "resumed" por Android pero nunca completa el dibujo del
 * primer frame - todos los hilos sanos e inactivos, sin bloqueo, sin ANR,
 * sin crash, solo invisible para siempre. Un arranque de proceso nuevo
 * siempre funciono en las pruebas; la reanudacion rapida de una Activity
 * ya existente a veces no. Esto fuerza la reconstruccion completa de la
 * Activity para evitar quedar atascado en ese camino.
 *
 * No hay garantia de que resuelva el problema al 100% (podria estar mas
 * abajo, en el compositor/SurfaceFlinger) - es la mitigacion mas cercana
 * disponible desde la app misma. No hace nada en iOS (el modulo no existe
 * ahi) ni si por algun motivo el modulo no esta enlazado en este build -
 * falla en silencio, nunca debe romper el flujo normal de la app.
 */
export function recrearActividadNativa(): void {
  if (Platform.OS !== 'android') return;
  try {
    NativeModules.RecreateActivity?.recreate?.();
  } catch {
    // best-effort - si falla, la app sigue con lo que ya tenia en pantalla
  }
}
