/**
 * Aviso no intrusivo, anclado abajo de la pantalla, invitando a actualizar
 * la app cuando hay una versión nueva en Play Store — via `useActualizacionApp`
 * (API nativa de Google Play, no depende de ningún servidor de Expo).
 *
 * Antes esto también cubría actualizaciones OTA (EAS Update, solo JS, via
 * `useActualizacionOTA`), pero ese mecanismo dependía de contactar a
 * u.expo.dev — un dominio que en la práctica quedó bloqueado por el
 * filtrado de DNS de algunos celulares/redes (ver Soporte: entradas
 * "OTA/verificar:excepcion", "Failed to download remote update"), fuera de
 * control de la app. Se decidió simplificar: TODA actualización, grande o
 * chica, sale por Play Store (pipeline ya probado: GitHub Actions compila
 * y firma el .aab y lo sube solo a Internal testing/producción vía la
 * Android Publisher API de Google Cloud). Menos piezas moviéndose, sin
 * depender de un tercer servicio (Expo) para que la app reciba mejoras.
 *
 * Nada se aplica sin que el usuario toque "Actualizar": autorización previa
 * siempre. Se monta una sola vez en el layout raíz (ver app/_layout.tsx)
 * para que aparezca sin importar en qué pantalla esté el usuario.
 */
import React from 'react';
import { View, Text, StyleSheet, TouchableOpacity } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { Colors, Typography, Spacing, Radius, Shadow, moderateScale } from '../../theme';
import { useActualizacionApp } from '../../hooks/useActualizacionApp';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

export const BannerActualizacion: React.FC = () => {
  const nativa = useActualizacionApp();
  const insets = useSafeAreaInsets();   // [v2.3] sobre los botones del celular

  if (nativa.disponible) {
    return (
      <View style={[styles.contenedor, { bottom: Spacing.xl + insets.bottom }, Shadow.lg]} pointerEvents="box-none">
        <View style={styles.tarjeta}>
          <Ionicons name="arrow-up-circle" size={moderateScale(22)} color={Colors.warning} />
          <View style={styles.textos}>
            <Text style={styles.titulo}>Nueva versión disponible</Text>
            <Text style={styles.subtitulo}>
              Actualiza CaseritoAI para tener las últimas mejoras
            </Text>
          </View>
          <View style={styles.acciones}>
            {!nativa.esInmediataSugerida && (
              <TouchableOpacity onPress={nativa.descartar} style={styles.botonDescartar}>
                <Text style={styles.textoDescartar}>Después</Text>
              </TouchableOpacity>
            )}
            <TouchableOpacity
              onPress={() => nativa.actualizar(nativa.esInmediataSugerida)}
              style={styles.botonActualizar}
            >
              <Text style={styles.textoActualizar}>Actualizar</Text>
            </TouchableOpacity>
          </View>
        </View>
      </View>
    );
  }

  return null;
};

const styles = StyleSheet.create({
  contenedor: {
    position: 'absolute',
    left: Spacing.base,
    right: Spacing.base,
    bottom: Spacing.xl,
    zIndex: 999,
  },
  tarjeta: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: Colors.white,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: Colors.warningLight,
    padding: Spacing.md,
    gap: Spacing.sm,
  },
  textos: {
    flex: 1,
  },
  titulo: {
    fontSize: Typography.sm,
    fontWeight: Typography.semibold,
    color: Colors.textPrimary,
  },
  subtitulo: {
    fontSize: Typography.xs,
    color: Colors.textSecondary,
    marginTop: 2,
  },
  acciones: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.xs,
  },
  botonDescartar: {
    paddingHorizontal: Spacing.sm,
    paddingVertical: Spacing.xs,
  },
  textoDescartar: {
    fontSize: Typography.xs,
    color: Colors.textSecondary,
  },
  botonActualizar: {
    backgroundColor: Colors.warning,
    borderRadius: Radius.md,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.xs,
  },
  textoActualizar: {
    fontSize: Typography.xs,
    fontWeight: Typography.semibold,
    color: Colors.white,
  },
});
