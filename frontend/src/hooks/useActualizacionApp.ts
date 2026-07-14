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
import { useCallback, useEffect, useState } from 'react';
import { Platform } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as ExpoInAppUpdates from 'expo-in-app-updates';
import Toast from 'react-native-toast-message';

const CLAVE_VERSION_DESCARTADA = '@caseritoai:version_actualizacion_descartada';

interface EstadoActualizacion {
  disponible: boolean;
  esInmediataSugerida: boolean;
  storeVersion: string | null;
}

export function useActualizacionApp() {
  const [estado, setEstado] = useState<EstadoActualizacion>({
    disponible: false,
    esInmediataSugerida: false,
    storeVersion: null,
  });
  const [verificando, setVerificando] = useState(false);

  const verificar = useCallback(async () => {
    if (__DEV__ || Platform.OS !== 'android') return;

    setVerificando(true);
    try {
      const resultado = await ExpoInAppUpdates.checkForUpdate();
      if (!resultado.updateAvailable) {
        setEstado({ disponible: false, esInmediataSugerida: false, storeVersion: null });
        return;
      }

      // Si el usuario ya descartó el aviso para esta misma versión, no
      // volver a mostrarlo hasta que Play Store publique una versión nueva.
      const versionDescartada = await AsyncStorage.getItem(CLAVE_VERSION_DESCARTADA);
      if (versionDescartada === resultado.storeVersion) {
        setEstado({ disponible: false, esInmediataSugerida: false, storeVersion: null });
        return;
      }

      setEstado({
        disponible: true,
        esInmediataSugerida: Boolean(resultado.serverUpdateType === 'IMMEDIATE' && resultado.immediateAllowed),
        storeVersion: resultado.storeVersion ?? null,
      });
    } catch (error) {
      // Fallo de red o de Play Services no debe romper la app — solo no
      // se muestra el aviso.
      console.warn('[useActualizacionApp] No se pudo verificar actualización:', error);
    } finally {
      setVerificando(false);
    }
  }, []);

  useEffect(() => {
    verificar();
  }, [verificar]);

  const actualizar = useCallback(async (inmediata: boolean) => {
    try {
      // Play Core puede resolver `false` SIN lanzar excepción (ej. si el
      // tipo de actualización pedido ya no está disponible en ese momento)
      // — antes esto se ignoraba y el botón "Actualizar" no hacía nada
      // visible. Ahora, si no se pudo iniciar, se lo decimos al usuario en
      // vez de quedarnos callados.
      const iniciada = await ExpoInAppUpdates.startUpdate(inmediata);
      if (!iniciada) {
        Toast.show({
          type: 'info',
          text1: 'No se pudo iniciar la actualización',
          text2: 'Intenta de nuevo en unos minutos, o actualiza desde Play Store',
        });
      }
    } catch (error) {
      console.warn('[useActualizacionApp] No se pudo iniciar la actualización:', error);
      Toast.show({
        type: 'error',
        text1: 'No se pudo iniciar la actualización',
        text2: 'Verifica tu conexión e intenta de nuevo',
      });
    }
  }, []);

  const descartar = useCallback(async () => {
    if (estado.storeVersion) {
      await AsyncStorage.setItem(CLAVE_VERSION_DESCARTADA, estado.storeVersion);
    }
    setEstado({ disponible: false, esInmediataSugerida: false, storeVersion: null });
  }, [estado.storeVersion]);

  return { ...estado, verificando, actualizar, descartar };
}
