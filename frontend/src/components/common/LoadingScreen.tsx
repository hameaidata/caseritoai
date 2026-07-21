/**
 * Pantalla de carga de la app — se muestra brevemente mientras loadToken()
 * (authStore.ts) borra la sesión guardada al arrancar. Reemplaza el hueco
 * en blanco que había antes.
 *
 * Desde que se exige login en cada arranque nuevo (pedido explícito del
 * usuario — ver comentario largo junto a loadToken en authStore.ts),
 * loadToken() ya no valida nada contra el backend: solo borra el token
 * local, así que esta pantalla debería resolver casi al instante. El botón
 * de acá abajo queda como red de seguridad genérica por si esa limpieza
 * local se demora por algún motivo puntual (ej. AsyncStorage a medias),
 * no porque se espere una demora real en el uso normal.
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
