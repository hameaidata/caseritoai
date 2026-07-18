/**
 * Almacenamiento del token de sesion (JWT, dura 7 dias - ver
 * ACCESS_TOKEN_EXPIRE_MINUTES en el backend).
 *
 * Antes usaba expo-secure-store (cifrado via el Android Keystore). Se
 * cambio a AsyncStorage (misma base que ya usan errorLogger y las
 * preferencias de la app - SQLite privado de la app, sin pasar por
 * Keystore) tras confirmar en un dispositivo real que la entrada de
 * SecureStore podia quedar en un estado danado que ni reintentos con
 * timeout ni varios minutos de espera resolvian solos - la unica forma de
 * destrabar la app era borrar TODO el almacenamiento desde Ajustes de
 * Android (lo que de paso regenera la clave de Keystore). Ese mismo
 * patron (Keystore saturado/corrupto tras cerrar muchas apps de golpe
 * desde recientes) fue la causa raiz de varias sesiones de debugging
 * seguidas - ver historial de commits en authStore.ts.
 *
 * Trade-off aceptado a proposito (confirmado con el usuario): el token ya
 * no tiene cifrado por hardware, pero sigue en el espacio de
 * almacenamiento PRIVADO de la app - ninguna otra app lo puede leer sin
 * acceso root al telefono, mismo nivel de proteccion que usan la mayoria
 * de apps que no son bancarias. Es un JWT de sesion (7 dias, revocable en
 * cualquier momento por logout() o por un 401 real del backend), no una
 * contraseña ni un dato permanente - la perdida de cifrado por hardware
 * es un riesgo menor comparado con dejar al usuario sin poder entrar a
 * su propio negocio.
 */
import AsyncStorage from '@react-native-async-storage/async-storage';

const CLAVE_TOKEN = '@caseritoai:access_token';

export const tokenStorage = {
  obtener: (): Promise<string | null> => AsyncStorage.getItem(CLAVE_TOKEN),
  guardar: (token: string): Promise<void> => AsyncStorage.setItem(CLAVE_TOKEN, token),
  borrar: (): Promise<void> => AsyncStorage.removeItem(CLAVE_TOKEN),
};
