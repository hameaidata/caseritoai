/**
 * Detecta si hay una versión más nueva de CaseritoAI publicada en Play
 * Store (vía la API nativa de Google Play "In-App Updates") y expone el
 * estado + una función para lanzar la actualización.
 *
 * No se ejecuta en desarrollo (__DEV__) ni en web — solo tiene sentido en
 * un build real instalado desde Play Store/Internal Testing, ya que
 * consulta directo contra la ficha publicada de la app.
 *
 * Si Play Store marca la actualización con prioridad alta (4 o más, algo
 * que se configura al publicar el release), Android la trata como
 * "inmediata" (pantalla bloqueante). Con prioridad normal, es "flexible":
 * se muestra un aviso no intrusivo y el usuario decide cuándo actualizar
 * — por eso este hook por defecto invita, no obliga.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState, Linking, Platform } from 'react-native';
import * as Application from 'expo-application';
import Constants from 'expo-constants';
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as ExpoInAppUpdates from 'expo-in-app-updates';
import Toast from 'react-native-toast-message';

const CLAVE_VERSION_DESCARTADA = '@caseritoai:version_actualizacion_descartada';
const PAQUETE = (Constants.expoConfig?.android?.package as string | undefined) || 'com.caseritoai.app';
/** versionCode real del build instalado (el de app.json no cambia entre builds). */
export const VERSION_INSTALADA = Application.nativeBuildVersion ?? null;
// [v2.2] Se vuelve a revisar al volver a la app (no solo al abrirla de cero)
const REVISAR_CADA_MS = 10 * 60 * 1000;

export type ResultadoVerificacion =
  | { tipo: 'disponible'; storeVersion: string | null }
  | { tipo: 'al_dia' }
  | { tipo: 'error'; mensaje: string };

/** Traduce los errores de Play Core a algo que el usuario entienda. */
function explicarError(error: any): string {
  const t = String(error?.message || error || '');
  if (/-10|APP_NOT_OWNED|not owned/i.test(t)) return 'Esta copia de la app no se instaló desde Google Play (o no con esta cuenta), por eso Play no puede avisar de versiones nuevas. Instálala desde Play Store.';
  if (/-9|PLAY_STORE_NOT_FOUND|not found/i.test(t)) return 'Este celular no tiene Google Play Store.';
  if (/-2|API_NOT_AVAILABLE/i.test(t)) return 'Google Play no permite revisar actualizaciones en este celular. Actualiza desde Play Store.';
  if (/network|-3|timeout/i.test(t)) return 'Sin conexión con Google Play. Revisa tu internet.';
  return 'Google Play no respondió. Abre Play Store → Mis apps para actualizar.';
}

/**
 * Plan B: abrir la ficha de CaseritoAI en Play Store. Play Core no siempre puede
 * iniciar la actualización dentro de la app (descarga ya en curso, el tipo de
 * actualización pedido no está permitido, la versión aún se está propagando o la
 * app no se instaló desde Play Store). En la ficha el botón "Actualizar" siempre
 * funciona, así que el usuario nunca se queda trabado con un mensaje.
 */
async function abrirPlayStore(): Promise<boolean> {
  for (const url of [`market://details?id=${PAQUETE}`, `https://play.google.com/store/apps/details?id=${PAQUETE}`]) {
    try {
      await Linking.openURL(url);
      return true;
    } catch {
      // probar la siguiente
    }
  }
  return false;
}

interface EstadoActualizacion {
  disponible: boolean;
  esInmediataSugerida: boolean;
  storeVersion: string | null;
}

export function useActualizacionApp() {
  const [permitidos, setPermitidos] = useState<{ inmediata: boolean; flexible: boolean }>({ inmediata: true, flexible: true });
  const [estado, setEstado] = useState<EstadoActualizacion>({
    disponible: false,
    esInmediataSugerida: false,
    storeVersion: null,
  });
  const [verificando, setVerificando] = useState(false);
  const ultima = useRef(0);

  /** manual = true: botón "Buscar actualizaciones" (ignora el "Después" y devuelve el resultado). */
  const verificar = useCallback(async (manual = false): Promise<ResultadoVerificacion | undefined> => {
    if (__DEV__ || Platform.OS !== 'android') return manual ? { tipo: 'error', mensaje: 'Solo disponible en la app instalada desde Google Play.' } : undefined;

    ultima.current = Date.now();
    setVerificando(true);
    try {
      const resultado = await ExpoInAppUpdates.checkForUpdate();
      if (!resultado.updateAvailable) {
        setEstado({ disponible: false, esInmediataSugerida: false, storeVersion: null });
        return { tipo: 'al_dia' };
      }

      // Si el usuario ya descartó el aviso para esta misma versión, no
      // volver a mostrarlo hasta que Play Store publique una versión nueva.
      const versionDescartada = await AsyncStorage.getItem(CLAVE_VERSION_DESCARTADA);
      if (!manual && versionDescartada === resultado.storeVersion) {
        setEstado({ disponible: false, esInmediataSugerida: false, storeVersion: null });
        return { tipo: 'disponible', storeVersion: resultado.storeVersion ?? null };
      }

      setPermitidos({ inmediata: resultado.immediateAllowed !== false, flexible: resultado.flexibleAllowed !== false });
      setEstado({
        disponible: true,
        esInmediataSugerida: Boolean(resultado.serverUpdateType === 'IMMEDIATE' && resultado.immediateAllowed),
        storeVersion: resultado.storeVersion ?? null,
      });
      return { tipo: 'disponible', storeVersion: resultado.storeVersion ?? null };
    } catch (error) {
      // Fallo de red o de Play Services no debe romper la app — solo no
      // se muestra el aviso (y el botón manual explica qué pasó).
      console.warn('[useActualizacionApp] No se pudo verificar actualización:', error);
      return { tipo: 'error', mensaje: explicarError(error) };
    } finally {
      setVerificando(false);
    }
  }, []);

  useEffect(() => {
    verificar();
    // [v2.2] Antes solo se revisaba al abrir la app de cero; si quedaba en
    // segundo plano nunca se enteraba de la versión nueva.
    const sub = AppState.addEventListener('change', (e) => {
      if (e === 'active' && Date.now() - ultima.current > REVISAR_CADA_MS) verificar();
    });
    return () => sub.remove();
  }, [verificar]);

  const actualizar = useCallback(async (inmediata: boolean) => {
    // Se pide el tipo que Play permite (si la flexible no está permitida, la
    // inmediata, y al revés). Si Play no deja iniciar ninguno, se abre la ficha
    // de Play Store en vez de mostrar "intenta en unos minutos".
    const preferida = inmediata ? permitidos.inmediata : !permitidos.flexible && permitidos.inmediata;
    const intentos = [preferida, !preferida];
    for (const tipo of intentos) {
      try {
        if (await ExpoInAppUpdates.startUpdate(tipo)) {
          if (!tipo) {
            Toast.show({ type: 'info', text1: 'Descargando la actualización', text2: 'Se instalará sola al terminar. Puedes seguir usando la app.' });
          }
          return;
        }
      } catch (error) {
        console.warn('[useActualizacionApp] No se pudo iniciar la actualización:', error);
      }
    }
    if (await abrirPlayStore()) {
      Toast.show({ type: 'info', text1: 'Abriendo Play Store', text2: 'Toca "Actualizar" en la ficha de CaseritoAI' });
    } else {
      Toast.show({ type: 'error', text1: 'No se pudo abrir Play Store', text2: 'Búscala como CaseritoAI y toca "Actualizar"' });
    }
  }, [permitidos]);

  const descartar = useCallback(async () => {
    if (estado.storeVersion) {
      await AsyncStorage.setItem(CLAVE_VERSION_DESCARTADA, estado.storeVersion);
    }
    setEstado({ disponible: false, esInmediataSugerida: false, storeVersion: null });
  }, [estado.storeVersion]);

  return { ...estado, verificando, verificar, actualizar, descartar, abrirPlayStore };
}
