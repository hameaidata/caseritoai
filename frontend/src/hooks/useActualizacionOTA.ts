/**
 * Detecta si hay una actualización OTA (EAS Update) publicada — cambios de
 * JS/estilos/textos que no requieren pasar por Play Store — y expone el
 * estado + una función para aplicarla.
 *
 * `app.json` tiene `updates.checkAutomatically: "NEVER"` a propósito: sin
 * eso, expo-updates revisa y aplica solo al reiniciar la app, sin avisar.
 * Con este hook, la app solo revisa cuando nosotros se lo pedimos, y solo
 * descarga/aplica cuando el usuario lo confirma desde la UI (ver
 * BannerActualizacion) — igual que ya pasa con la actualización nativa.
 *
 * No corre en desarrollo (__DEV__): en local no hay servidor de updates
 * real detrás del bundle que Metro sirve.
 */
import { useCallback, useEffect, useState } from 'react';
import * as Updates from 'expo-updates';
import Toast from 'react-native-toast-message';
import { errorLogger } from '../services/errorLogger';

interface EstadoOTA {
  disponible: boolean;
  aplicando: boolean;
}

export function useActualizacionOTA() {
  const [estado, setEstado] = useState<EstadoOTA>({ disponible: false, aplicando: false });

  const verificar = useCallback(async () => {
    if (__DEV__) return;
    try {
      // Diagnostico: queda en Soporte con que update esta corriendo
      // ahora mismo y a que canal esta consultando. Antes esto no se
      // registraba en ningun lado - si checkForUpdateAsync fallaba (red,
      // servidor de u.expo.dev, config del build), el usuario no veia
      // absolutamente nada y no habia forma de saber por que, ni siquiera
      // revisando Soporte (mismo patron de fallo silencioso que tenia el
      // boton de voz).
      errorLogger.log(
        new Error(
          `Chequeo OTA - updateId actual: ${Updates.updateId ?? '(build nativo, sin OTA aplicado aun)'} - ` +
          `runtimeVersion: ${Updates.runtimeVersion ?? 'desconocido'} - canal: ${Updates.channel ?? 'desconocido'}`
        ),
        'OTA/verificar:info'
      );
      const resultado = await Updates.checkForUpdateAsync();
      setEstado((prev) => ({ ...prev, disponible: resultado.isAvailable }));
      if (!resultado.isAvailable) {
        errorLogger.log(new Error('checkForUpdateAsync devolvio isAvailable=false'), 'OTA/verificar:no-disponible');
      }
    } catch (error) {
      // Sin red, o Updates no disponible en este build (ej. Expo Go) — no
      // debe romper la app, solo no se muestra el aviso. Pero SI queda
      // registrado en Soporte para poder diagnosticar sin acceso al
      // celular.
      console.warn('[useActualizacionOTA] No se pudo verificar actualización OTA:', error);
      errorLogger.log(error, 'OTA/verificar:excepcion');
    }
  }, []);

  useEffect(() => {
    verificar();
  }, [verificar]);

  const aplicar = useCallback(async () => {
    setEstado((prev) => ({ ...prev, aplicando: true }));
    try {
      await Updates.fetchUpdateAsync();
      await Updates.reloadAsync();
    } catch (error) {
      // Antes esto solo quedaba en console.warn - el usuario tocaba
      // "Actualizar" y no pasaba nada visible. Causa mas probable: el canal
      // de EAS Update (expo-channel-name) no estaba embebido en el build
      // nativo porque el .aab se compila con Gradle directo, no con el
      // comando eas build (ver AndroidManifest.xml, meta-data
      // UPDATES_CONFIGURATION_REQUEST_HEADERS_KEY, agregado a mano).
      console.warn('[useActualizacionOTA] No se pudo aplicar actualización OTA:', error);
      Toast.show({
        type: 'error',
        text1: 'No se pudo aplicar la actualización',
        text2: 'Verifica tu conexión e intenta de nuevo',
      });
      setEstado((prev) => ({ ...prev, aplicando: false }));
    }
  }, []);

  const descartar = useCallback(() => {
    setEstado((prev) => ({ ...prev, disponible: false }));
  }, []);

  return { ...estado, aplicar, descartar };
}
