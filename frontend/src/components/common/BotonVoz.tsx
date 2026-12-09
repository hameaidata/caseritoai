/**
 * Botón de micrófono que graba audio y devuelve base64 (fiados, proveedores, compras).
 * [v2.2] Mantener para hablar, corte por silencio y grabación liviana (useGrabadorVoz).
 */
import React, { useRef, memo, useEffect } from 'react';
import { View, TouchableOpacity, Text, StyleSheet, Animated } from 'react-native';
import { Audio } from 'expo-av';
import { useGrabadorVoz } from '../../hooks/useGrabadorVoz';
import { Ionicons } from '@expo/vector-icons';
import * as FileSystem from 'expo-file-system/legacy'; // [v2] SDK 54: la API clásica pasó a /legacy
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { errorLogger } from '../../services/errorLogger';

// Preset para voz con buena precisión para Whisper:
// 44.1kHz mono 64kbps — balance entre tamaño y precisión de reconocimiento.
// Valores numéricos directos para evitar imports undefined en algunos builds de Expo.
// AndroidOutputFormat.MPEG_4 = 2, AndroidAudioEncoder.AAC = 3, IOSAudioQuality.MEDIUM = 64
export const VOZ_PRESET: Audio.RecordingOptions = {
  android: {
    extension: '.m4a',
    outputFormat: 2,   // AndroidOutputFormat.MPEG_4
    audioEncoder: 3,   // AndroidAudioEncoder.AAC
    sampleRate: 44100, // 44.1kHz para máxima claridad con Whisper
    numberOfChannels: 1,
    bitRate: 64000,    // 64kbps — buena calidad sin ser demasiado grande
  },
  ios: {
    extension: '.m4a',
    audioQuality: 64,  // IOSAudioQuality.MEDIUM
    sampleRate: 44100,
    numberOfChannels: 1,
    bitRate: 64000,
    linearPCMBitDepth: 16,
    linearPCMIsBigEndian: false,
    linearPCMIsFloat: false,
  },
  web: { mimeType: 'audio/webm', bitsPerSecond: 64000 },
};

interface BotonVozProps {
  onAudioReady: (audioBase64: string) => void;
  onError?: (error: string) => void;
  disabled?: boolean;
}

export const BotonVoz: React.FC<BotonVozProps> = memo(({ onAudioReady, onError, disabled }) => {
  // [v2.2] Mantener presionado para hablar (soltar = enviar) o toque corto (otro toque o
  // 1.5 s de silencio = enviar; máximo 30 s). El micrófono nunca queda prendido.
  const pulseAnim = useRef(new Animated.Value(1)).current;
  const pulsadoEnRef = useRef(0);
  const terminarRef = useRef<() => void>(() => {});
  const { grabando, segundos, iniciar, detener } = useGrabadorVoz({ onAutoDetener: () => terminarRef.current() });

  useEffect(() => {
    if (!grabando) { pulseAnim.stopAnimation(); pulseAnim.setValue(1); return; }
    const anim = Animated.loop(Animated.sequence([
      Animated.timing(pulseAnim, { toValue: 1.3, duration: 500, useNativeDriver: true }),
      Animated.timing(pulseAnim, { toValue: 1, duration: 500, useNativeDriver: true }),
    ]));
    anim.start();
    return () => anim.stop();
  }, [grabando, pulseAnim]);

  const terminar = async () => {
    const uri = await detener();
    if (!uri) return;
    try {
      onAudioReady(await FileSystem.readAsStringAsync(uri, { encoding: FileSystem.EncodingType.Base64 }));
    } catch (e) {
      errorLogger.log(e, 'BotonVoz/terminar');
      onError?.('Error al procesar audio');
    }
  };
  terminarRef.current = terminar;

  const alPulsar = () => {
    if (grabando) { terminar(); return; }
    pulsadoEnRef.current = Date.now();
    iniciar().then(ok => {
      if (!ok) { pulsadoEnRef.current = 0; onError?.('No se pudo usar el micrófono. Revisa el permiso.'); }
    });
  };

  const alSoltar = () => {
    const desde = pulsadoEnRef.current;
    pulsadoEnRef.current = 0;
    if (desde && Date.now() - desde > 400) terminar();
  };

  return (
    <View style={styles.container}>
      <Animated.View style={[styles.pulse, grabando && { transform: [{ scale: pulseAnim }] }]}>
        <TouchableOpacity
          style={[styles.button, grabando && styles.buttonGrabando, disabled && styles.buttonDisabled]}
          onPressIn={alPulsar}
          onPressOut={alSoltar}
          disabled={disabled}
          activeOpacity={0.8}
          accessibilityLabel={grabando ? 'Detener y enviar' : 'Mantén presionado para hablar'}
        >
          <Ionicons
            name={grabando ? 'stop' : 'mic'}
            size={moderateScale(32)}
            color={Colors.white}
          />
        </TouchableOpacity>
      </Animated.View>
      <Text style={styles.hint}>
        {grabando ? `Escuchando… ${segundos}s · suelta o calla para enviar` : 'Mantén presionado y habla'}
      </Text>
    </View>
  );
});

const styles = StyleSheet.create({
  container: { alignItems: 'center', gap: Spacing.sm },
  pulse: {
    borderRadius: Radius.full,
    padding: Spacing.sm,
    backgroundColor: Colors.primaryLight,
  },
  button: {
    width: moderateScale(72),
    height: moderateScale(72),
    borderRadius: Radius.full,
    backgroundColor: Colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  buttonGrabando: { backgroundColor: Colors.danger },
  buttonDisabled: { backgroundColor: Colors.gray300 },
  hint: {
    fontSize: Typography.sm,
    color: Colors.textSecondary,
    fontWeight: Typography.medium,
  },
});
