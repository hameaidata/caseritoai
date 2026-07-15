/**
 * Utilidad compartida: agrega un límite de tiempo a cualquier promesa.
 *
 * Ya existía una copia de esto SOLO dentro de authStore.ts (para proteger la
 * lectura de SecureStore, que a veces se queda colgada sin resolver ni
 * rechazar nunca — ver el bug documentado ahí: "se queda cargando para
 * siempre al reabrir la app"). El mismo patrón de promesa-que-nunca-se-
 * resuelve-ni-se-rechaza puede pasar con CUALQUIER llamada a un módulo
 * nativo, no solo SecureStore — en particular, `Audio.getPermissionsAsync()`
 * de expo-av (usada para grabar fiados/ventas por voz). Sin este límite, un
 * cuelgue ahí deja el botón de micrófono sin responder para siempre, sin
 * ningún error visible en ningún lado.
 */
export function conLimiteDeTiempo<T>(promesa: Promise<T>, ms: number, mensaje: string): Promise<T> {
  return Promise.race([
    promesa,
    new Promise<T>((_, reject) => setTimeout(() => reject(new Error(mensaje)), ms)),
  ]);
}
