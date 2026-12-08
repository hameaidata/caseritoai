/**
 * [v2.1] Identidad del teléfono para el límite de dispositivos del plan.
 *
 * [APRENDE] El backend cuenta TELÉFONOS, no inicios de sesión. Para eso la
 * app envía en cada petición:
 *   - X-Device-Id: huella del Android ID (no el ID en crudo). El Android ID
 *     es propio de esta app + este teléfono y sobrevive a reinstalaciones, así
 *     que reinstalar o volver a iniciar sesión NO consume otro cupo.
 *   - X-Device-Name: "Samsung SM-A155M", para que el admin reconozca el equipo.
 * Si el Android ID no está disponible (web, emulador raro) se usa un
 * identificador aleatorio guardado en el teléfono.
 */
import { Platform } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Application from 'expo-application';

const CLAVE_RESPALDO = 'caserito.device_id';
let _cache: { id: string; nombre: string } | null = null;

// Hash no criptográfico de 64 bits (cyrb53 con dos semillas). Basta para no
// enviar el Android ID en crudo; no protege ningún secreto.
function huella(texto: string): string {
  const h = (seed: number) => {
    let h1 = 0xdeadbeef ^ seed, h2 = 0x41c6ce57 ^ seed;
    for (let i = 0; i < texto.length; i++) {
      const c = texto.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 2654435761);
      h2 = Math.imul(h2 ^ c, 1597334677);
    }
    h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
    h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
    return (h2 >>> 0).toString(16).padStart(8, '0') + (h1 >>> 0).toString(16).padStart(8, '0');
  };
  return h(1) + h(2);
}

function aleatorio(): string {
  let s = '';
  for (let i = 0; i < 32; i++) s += Math.floor(Math.random() * 16).toString(16);
  return s;
}

function nombreEquipo(): string {
  const c: any = (Platform as any).constants ?? {};
  const marca = String(c.Brand ?? c.Manufacturer ?? '').trim();
  const modelo = String(c.Model ?? '').trim();
  const n = [marca && marca[0].toUpperCase() + marca.slice(1), modelo].filter(Boolean).join(' ');
  return (n || `${Platform.OS} ${Platform.Version ?? ''}`.trim()).replace(/[^\x20-\x7E]/g, '').slice(0, 100);
}

export async function obtenerDispositivo(): Promise<{ id: string; nombre: string }> {
  if (_cache) return _cache;
  let id: string | null = null;
  try {
    if (Platform.OS === 'android') {
      const androidId = Application.getAndroidId();
      if (androidId) id = 'a-' + huella(androidId);
    }
  } catch {
    // sin Android ID: se usa el respaldo
  }
  if (!id) {
    try {
      id = await AsyncStorage.getItem(CLAVE_RESPALDO);
      if (!id) {
        id = 'r-' + aleatorio();
        await AsyncStorage.setItem(CLAVE_RESPALDO, id);
      }
    } catch {
      id = 'r-' + aleatorio();
    }
  }
  _cache = { id, nombre: nombreEquipo() };
  return _cache;
}
