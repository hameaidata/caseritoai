import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';

interface SaldoBadgeProps {
  monto: number;
  size?: 'sm' | 'md' | 'lg';
}

export const SaldoBadge: React.FC<SaldoBadgeProps> = ({ monto, size = 'md' }) => {
  const isPositive = monto > 0;
  const isZero = monto === 0;

  const bgColor = isZero ? Colors.gray100 : isPositive ? Colors.dangerLight : Colors.secondaryLight;
  const textColor = isZero ? Colors.gray500 : isPositive ? Colors.danger : Colors.secondary;
  const label = isZero ? 'Sin deuda' : isPositive ? `S/${monto.toFixed(2)}` : `S/${Math.abs(monto).toFixed(2)}`;

  return (
    <View style={[styles.badge, { backgroundColor: bgColor }, styles[size]]}>
      <Text style={[styles.text, { color: textColor }, styles[`text_${size}`]]}>
        {label}
      </Text>
    </View>
  );
};

const styles = StyleSheet.create({
  badge: {
    borderRadius: Radius.full,
    alignSelf: 'flex-start',
  },
  sm: { paddingHorizontal: Spacing.sm, paddingVertical: 2 },
  md: { paddingHorizontal: Spacing.md, paddingVertical: Spacing.xs },
  lg: { paddingHorizontal: Spacing.base, paddingVertical: Spacing.sm },
  text: { fontWeight: Typography.bold },
  text_sm: { fontSize: Typography.xs },
  text_md: { fontSize: Typography.sm },
  text_lg: { fontSize: Typography.base },
});
