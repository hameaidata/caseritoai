import React from 'react';
import { View, StyleSheet, ViewStyle, StyleProp } from 'react-native';
import { Colors, Spacing, Radius, Shadow } from '../../theme';

interface CardProps {
  children: React.ReactNode;
  style?: StyleProp<ViewStyle>;
  padding?: 'none' | 'sm' | 'md' | 'lg';
  shadow?: 'none' | 'sm' | 'md';
}

export const Card: React.FC<CardProps> = ({
  children, style, padding = 'md', shadow = 'sm',
}) => (
  <View style={[
    styles.card,
    shadow !== 'none' && Shadow[shadow],
    padding !== 'none' && styles[`pad_${padding}`],
    style,
  ]}>
    {children}
  </View>
);

const styles = StyleSheet.create({
  card: {
    backgroundColor: Colors.white,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  pad_sm: { padding: Spacing.sm },
  pad_md: { padding: Spacing.base },
  pad_lg: { padding: Spacing.xl },
});
