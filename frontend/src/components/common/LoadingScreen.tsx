/**
 * Pantalla de carga de la app — se muestra mientras se valida la sesión
 * guardada y se cargan los datos iniciales (antes de decidir si mandar a
 * login o al home). Reemplaza el hueco en blanco que había antes.
 *
 * loadToken() (authStore.ts) ya tiene reintentos y un límite duro de 25s
 * para nunca quedarse pegado, pero en un celular muy saturado (ej. el
 * usuario tuvo muchas apps abiertas en segundo plano y las descartó todas
 * de un tirón desde la vista de recientes — el Keystore de Android queda
 * momentáneamente saturado) hasta 25s de espera se siente como que la app
 * "no responde". Por eso, a los pocos segundos aparece un botón para saltar
 * directo al login sin esperar nada más — el usuario nunca queda sin salida.
 */
import React, { useEffect, useState } from 'react';
import { View, Text, StyleSheet, Image, ActivityIndicator, TouchableOpacity } from 'react-native';
import { Colors, Typography, Spacing, moderateScale } from '../../theme';
import { useAuthStore } from '../../store/authStore';

const SEGUNDOS_ANTES_DE_MOSTRAR_ESCAPE = 5;

export const LoadingScreen: React.FC = () => {
  const [mostrarEscape, setMostrarEscape] = useState(false);
  const escaparCargaInicial = useAuthStore(s => s.escaparCargaInicial);

  useEffect(() => {
    const t = setTimeout(() => setMostrarEscape(true), SEGUNDOS_ANTES_DE_MOSTRAR_ESCAPE * 1000);
    return () => clearTimeout(t);
  }, []);

  return (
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

      {mostrarEscape && (
        <TouchableOpacity style={styles.botonEscape} onPress={escaparCargaInicial}>
          <Text style={styles.textoEscape}>¿Esto está tardando mucho?</Text>
          <Text style={styles.textoEscapeLink}>Toca aquí para ir al inicio de sesión</Text>
        </TouchableOpacity>
      )}

      <Text style={styles.creditoText}>Desarrollado por Hamer AI &amp; Data</Text>
    </View>
  );
};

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
  botonEscape: {
    position: 'absolute',
    bottom: Spacing['4xl'],
    alignItems: 'center',
    paddingHorizontal: Spacing.lg,
    paddingVertical: Spacing.sm,
  },
  textoEscape: {
    fontSize: Typography.xs,
    color: Colors.white,
    opacity: 0.75,
    textAlign: 'center',
  },
  textoEscapeLink: {
    fontSize: Typography.sm,
    fontWeight: Typography.semibold,
    color: Colors.white,
    textDecorationLine: 'underline',
    marginTop: 2,
  },
  creditoText: {
    position: 'absolute',
    bottom: Spacing['2xl'],
    fontSize: Typography.xs,
    color: Colors.white,
    opacity: 0.6,
  },
});
