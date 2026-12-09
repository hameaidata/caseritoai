/**
 * [v2.2] Grabador de voz ligero para ventas.
 *
 * - 16 kHz mono AAC a 32 kbps: es lo que usan los modelos de transcripción
 *   (todo se lleva a 16 kHz), así el archivo pesa ~4 KB por segundo, sube rápido
 *   con datos móviles y el micrófono trabaja menos (menos batería).
 * - Se detiene solo tras 1.5 s de silencio (después de haber hablado) o a los 30 s.
 * - El nivel del micrófono se lee cada 200 ms (suficiente para detectar silencio
 *   sin despertar la CPU a cada rato).
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Audio } from 'expo-av';
import { solicitarPermisoMicrofono } from '../services/permisos';
import { errorLogger } from '../services/errorLogger';

export const VOZ_PRESET_LIGERO: Audio.RecordingOptions = {
  isMeteringEnabled: true,
  android: {
    extension: '.m4a',
    outputFormat: 2,   // AndroidOutputFormat.MPEG_4
    audioEncoder: 3,   // AndroidAudioEncoder.AAC
    sampleRate: 16000,
    numberOfChannels: 1,
    bitRate: 32000,
  },
  ios: {
    extension: '.m4a',
    outputFormat: 'aac ',  // IOSOutputFormat.MPEG4AAC
    audioQuality: 64,      // IOSAudioQuality.MEDIUM
    sampleRate: 16000,
    numberOfChannels: 1,
    bitRate: 32000,
    linearPCMBitDepth: 16,
    linearPCMIsBigEndian: false,
    linearPCMIsFloat: false,
  },
  web: { mimeType: 'audio/webm', bitsPerSecond: 32000 },
};

export const SILENCIO_MS = 1500;
export const MAXIMO_MS = 30000;
const INTERVALO_MS = 200;
// El silencio se mide contra el ruido del propio local (radio, calle, refrigeradora):
// "hablando" = 12 dB sobre el ruido de fondo; "silencio" = volver a menos de 8 dB sobre él.
const SOBRE_RUIDO_VOZ_DB = 12;
const SOBRE_RUIDO_SILENCIO_DB = 8;
const VOZ_SEGURA_DB = -20;      // tan fuerte que siempre es voz

interface Opciones {
  /** Se llama cuando el grabador se detuvo solo (silencio o tiempo máximo). */
  onAutoDetener: () => void;
}

export function useGrabadorVoz({ onAutoDetener }: Opciones) {
  const [grabando, setGrabando] = useState(false);
  const [segundos, setSegundos] = useState(0);
  const recRef = useRef<Audio.Recording | null>(null);
  const iniciandoRef = useRef<Promise<boolean> | null>(null);
  const deteniendoRef = useRef(false);
  const autoRef = useRef(onAutoDetener);
  autoRef.current = onAutoDetener;

  const liberar = useCallback(async () => {
    const rec = recRef.current;
    recRef.current = null;
    setGrabando(false);
    if (!rec) return null;
    rec.setOnRecordingStatusUpdate(null);
    try {
      await rec.stopAndUnloadAsync();
    } catch {
      // ya estaba detenida (p. ej. grabación de menos de medio segundo)
    }
    // Devuelve el modo de audio normal (en iOS el altavoz queda bajo si se deja en grabación)
    Audio.setAudioModeAsync({ allowsRecordingIOS: false }).catch(() => {});
    return rec.getURI();
  }, []);

  const iniciar = useCallback(async (): Promise<boolean> => {
    if (recRef.current || iniciandoRef.current) return false;
    const tarea = (async () => {
      try {
        if (!(await solicitarPermisoMicrofono())) return false;
        await Audio.setAudioModeAsync({ allowsRecordingIOS: true, playsInSilentModeIOS: true });
        const rec = new Audio.Recording();
        await rec.prepareToRecordAsync(VOZ_PRESET_LIGERO);
        let hablo = false;
        let ultimoSonido = Date.now();
        let ruido: number | null = null;
        rec.setProgressUpdateInterval(INTERVALO_MS);
        rec.setOnRecordingStatusUpdate((st) => {
          if (!st.isRecording || deteniendoRef.current) return;
          const ms = st.durationMillis || 0;
          setSegundos(Math.floor(ms / 1000));
          const nivel = st.metering;
          if (typeof nivel === 'number' && nivel > -160) {
            // Ruido de fondo: baja rápido al nivel más bajo, sube muy lento (la voz no lo arrastra)
            ruido = ruido === null || nivel < ruido ? nivel : ruido + (nivel - ruido) * 0.02;
            const esVoz = nivel > VOZ_SEGURA_DB || nivel > ruido + SOBRE_RUIDO_VOZ_DB;
            if (esVoz) hablo = true;
            if (esVoz || (hablo && nivel > ruido + SOBRE_RUIDO_SILENCIO_DB)) ultimoSonido = Date.now();
          }
          const silencio = hablo && Date.now() - ultimoSonido >= SILENCIO_MS;
          if (silencio || ms >= MAXIMO_MS) autoRef.current();
        });
        deteniendoRef.current = false;
        await rec.startAsync();
        recRef.current = rec;
        setSegundos(0);
        setGrabando(true);
        return true;
      } catch (e) {
        errorLogger.log(e, 'useGrabadorVoz/iniciar');
        await liberar();
        return false;
      } finally {
        iniciandoRef.current = null;
      }
    })();
    iniciandoRef.current = tarea;
    return tarea;
  }, [liberar]);

  /** Detiene y devuelve la ruta del audio (null si no había grabación). */
  const detener = useCallback(async (): Promise<string | null> => {
    if (iniciandoRef.current) await iniciandoRef.current;   // soltó antes de que arrancara
    if (!recRef.current || deteniendoRef.current) return null;
    deteniendoRef.current = true;
    try {
      return await liberar();
    } finally {
      deteniendoRef.current = false;
    }
  }, [liberar]);

  // Libera el micrófono si la pantalla se cierra grabando
  useEffect(() => () => { liberar(); }, [liberar]);

  return { grabando, segundos, iniciar, detener };
}
