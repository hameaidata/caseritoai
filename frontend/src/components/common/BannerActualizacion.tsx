/**
 * Aviso no intrusivo, anclado abajo de la pantalla, invitando a actualizar
 * la app — cubre los dos caminos de actualización del proyecto:
 *
 * 1. Versión nueva en Play Store (nativo) — via `useActualizacionApp`.
 * 2. Actualización OTA (EAS Update, solo JS) — via `useActualizacionOTA`.
 *
 * En ambos casos NADA se aplica sin que el usuario toque "Actualizar": es
 * el requisito del proyecto (autorización previa siempre). Si hay una
 * versión nativa nueva, se prioriza ese aviso — instalarla ya trae
 * cualquier OTA que se haya publicado desde entonces.
 *
 * Se monta una sola vez en el layout raíz (ver app/_layout.tsx) para que
 * aparezca sin importar en qué pantalla esté el usuario.
 */
import React from 'react';
import { View, Text, StyleSheet, TouchableOpacity, ActivityIndicator } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { Colors, Typography, Spacing, Radius, Shadow, moderateScale } from '../../theme';
import { useActualizacionApp } from '../../hooks/useActualizacionApp';
import { useActualizacionOTA } from '../../hooks/useActualizacionOTA';

export const BannerActualizacion: React.FC = () => {
  const nativa = useActualizacionApp();
  const ota = useActualizacionOTA();

  if (nativa.disponible) {
    return (
      <View style={[styles.contenedor, Shadow.lg]} pointerEvents="box-none">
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

  if (ota.disponible) {
    return (
      <View style={[styles.contenedor, Shadow.lg]} pointerEvents="box-none">
        <View style={styles.tarjeta}>
          <Ionicons name="sparkles" size={moderateScale(22)} color={Colors.warning} />
          <View style={styles.textos}>
            <Text style={styles.titulo}>Hay mejoras listas</Text>
            <Text style={styles.subtitulo}>
              Se aplican al instante, sin pasar por Play Store
            </Text>
          </View>
          <View style={styles.acciones}>
            {!ota.aplicando && (
              <TouchableOpacity onPress={ota.descartar} style={styles.botonDescartar}>
                <Text style={styles.textoDescartar}>Después</Text>
              </TouchableOpacity>
            )}
            <TouchableOpacity
              onPress={ota.aplicar}
              style={styles.botonActualizar}
              disabled={ota.aplicando}
            >
              {ota.aplicando ? (
                <ActivityIndicator size="small" color={Colors.white} />
              ) : (
                <Text style={styles.textoActualizar}>Actualizar</Text>
              )}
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
