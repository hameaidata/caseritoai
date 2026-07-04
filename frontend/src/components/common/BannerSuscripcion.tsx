/**
 * Banner que aparece en la app cuando la suscripción está próxima a vencer o en trial.
 */
import React from 'react';
import { View, Text, TouchableOpacity, StyleSheet } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useRouter } from 'expo-router';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';

interface BannerSuscripcionProps {
  diasRestantes: number;
  operacionesRestantes: number;
  esTrial: boolean;
}

export const BannerSuscripcion: React.FC<BannerSuscripcionProps> = ({
  diasRestantes, operacionesRestantes, esTrial,
}) => {
  const router = useRouter();

  if (!esTrial || (diasRestantes > 5 && operacionesRestantes > 3)) return null;

  const urgente = diasRestantes <= 2 || operacionesRestantes <= 1;
  const bgColor = urgente ? Colors.dangerLight : Colors.warningLight;
  const borderColor = urgente ? Colors.danger : Colors.warning;
  const textColor = urgente ? Colors.danger : Colors.warning;

  return (
    <TouchableOpacity
      style={[styles.banner, { backgroundColor: bgColor, borderColor }]}
      onPress={() => router.push('/suscripcion')}
      activeOpacity={0.8}
    >
      <Ionicons name="warning" size={moderateScale(16)} color={textColor} />
      <View style={styles.texts}>
        <Text style={[styles.title, { color: textColor }]}>
          {diasRestantes === 0 ? 'Prueba vencida hoy' : `${diasRestantes} días de prueba restantes`}
        </Text>
        <Text style={[styles.sub, { color: textColor }]}>
          {operacionesRestantes} operaciones disponibles hoy · Toca para suscribirte
        </Text>
      </View>
      <Ionicons name="chevron-forward" size={moderateScale(16)} color={textColor} />
    </TouchableOpacity>
  );
};

const styles = StyleSheet.create({
  banner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    margin: Spacing.base,
    marginBottom: 0,
    padding: Spacing.md,
    borderRadius: Radius.lg,
    borderWidth: 1,
  },
  texts: { flex: 1 },
  title: { fontSize: Typography.sm, fontWeight: Typography.semibold },
  sub: { fontSize: Typography.xs },
});
