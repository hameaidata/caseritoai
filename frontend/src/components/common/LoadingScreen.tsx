/**
 * Pantalla de carga de la app — se muestra mientras se valida la sesión
 * guardada y se cargan los datos iniciales (antes de decidir si mandar a
 * login o al home). Reemplaza el hueco en blanco que había antes.
 */
import React from 'react';
import { View, Text, StyleSheet, Image, ActivityIndicator } from 'react-native';
import { Colors, Typography, Spacing, moderateScale } from '../../theme';

export const LoadingScreen: React.FC = () => (
  <View style={styles.container}>
    <View style={styles.centro}>
      <Image
        source={require('../../../assets/icon.png')}
        style={styles.icono}
        resizeMode="contain"
      />
      <Text style={styles.nombre}>CaseritoAI</Text>
      <ActivityIndicator color={Colors.warning} size="small" style={styles.spinner} />
    </View>

    <Text style={styles.creditoText}>Desarrollado por Hamer AI &amp; Data</Text>
  </View>
);

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: Colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  centro: {
    alignItems: 'center',
    gap: Spacing.md,
  },
  icono: {
    width: moderateScale(112),
    height: moderateScale(112),
    borderRadius: moderateScale(24),
  },
  nombre: {
    fontSize: Typography.xl,
    fontWeight: Typography.bold,
    color: Colors.white,
    letterSpacing: 0.5,
  },
  spinner: {
    marginTop: Spacing.sm,
  },
  creditoText: {
    position: 'absolute',
    bottom: Spacing['2xl'],
    fontSize: Typography.xs,
    color: Colors.white,
    opacity: 0.6,
  },
});
