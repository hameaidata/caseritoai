/**
 * Botón de micrófono que graba audio y devuelve base64.
 * Muestra animación de onda mientras graba.
 */
import React, { useState, useRef, memo, useEffect } from 'react';
import { View, TouchableOpacity, Text, StyleSheet, Animated } from 'react-native';
import { Audio } from 'expo-av';
import { Ionicons } from '@expo/vector-icons';
import * as FileSystem from 'expo-file-system/legacy'; // [v2] SDK 54: la API clásica pasó a /legacy
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { solicitarPermisoMicrofono } from '../../services/permisos';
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
  const [grabando, setGrabando] = useState(false);
  const recordingRef = useRef<Audio.Recording | null>(null);
  const pulseAnim = useRef(new Animated.Value(1)).current;

  // Cleanup: liberar micrófono si el componente se desmonta mientras graba
  useEffect(() => {
    return () => {
      if (recordingRef.current) {
        recordingRef.current.stopAndUnloadAsync().catch(() => {});
        recordingRef.current = null;
      }
      pulseAnim.stopAnimation();
    };
  }, []);

  const iniciarGrabacion = async () => {
    try {
      const concedido = await solicitarPermisoMicrofono();
      if (!concedido) {
        onError?.('Permiso de micrófono denegado');
        return;
      }

      await Audio.setAudioModeAsync({
        allowsRecordingIOS: true,
        playsInSilentModeIOS: true,
      });

      const recording = new Audio.Recording();
      await recording.prepareToRecordAsync(VOZ_PRESET);
      await recording.startAsync();
      recordingRef.current = recording;
      setGrabando(true);

      // Animación de pulso
      Animated.loop(
        Animated.sequence([
          Animated.timing(pulseAnim, { toValue: 1.3, duration: 500, useNativeDriver: true }),
          Animated.timing(pulseAnim, { toValue: 1, duration: 500, useNativeDriver: true }),
        ])
      ).start();
    } catch (e) {
      // Antes esto se tragaba en silencio si el componente que usa
      // BotonVoz no conectaba el prop `onError` (pasaba en la pantalla de
      // fiados/pagos/compras) - tocar el botón no hacía absolutamente nada
      // visible: ni diálogo de permiso, ni animación, ni error. Ahora
      // siempre queda registrado en el log de errores (visible en
      // Soporte) sin importar si la pantalla que lo usa conecta onError.
      errorLogger.log(e, 'BotonVoz/iniciarGrabacion');
      onError?.('Error al iniciar grabación');
    }
  };

  const detenerGrabacion = async () => {
    pulseAnim.stopAnimation();
    pulseAnim.setValue(1);
    setGrabando(false);

    try {
      if (!recordingRef.current) return;
      await recordingRef.current.stopAndUnloadAsync();
      const uri = recordingRef.current.getURI();
      recordingRef.current = null;

      if (uri) {
        const base64 = await FileSystem.readAsStringAsync(uri, {
          encoding: FileSystem.EncodingType.Base64,
        });
        onAudioReady(base64);
      }
    } catch (e) {
      errorLogger.log(e, 'BotonVoz/detenerGrabacion');
      onError?.('Error al procesar audio');
    }
  };

  const handlePress = () => {
    if (grabando) {
      detenerGrabacion();
    } else {
      iniciarGrabacion();
    }
  };

  return (
    <View style={styles.container}>
      <Animated.View style={[styles.pulse, grabando && { transform: [{ scale: pulseAnim }] }]}>
        <TouchableOpacity
          style={[styles.button, grabando && styles.buttonGrabando, disabled && styles.buttonDisabled]}
          onPress={handlePress}
          disabled={disabled}
          activeOpacity={0.8}
        >
          <Ionicons
            name={grabando ? 'stop' : 'mic'}
            size={moderateScale(32)}
            color={Colors.white}
          />
        </TouchableOpacity>
      </Animated.View>
      <Text style={styles.hint}>
        {grabando ? 'Toca para detener' : 'Toca y habla'}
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
