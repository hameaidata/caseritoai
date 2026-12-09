/** [v2.2] Selector de una opción en forma de "chips". */
import React from 'react';
import { ScrollView, Text, TouchableOpacity, StyleSheet, View } from 'react-native';
import { Colors, Typography, Spacing, Radius } from '../../theme';

export function Chips<T extends string>({ opciones, valor, onCambiar, scroll = false }: {
  opciones: { valor: T; texto: string }[]; valor: T | null | undefined; onCambiar: (v: T) => void; scroll?: boolean;
}) {
  const items = opciones.map((o) => (
    <TouchableOpacity key={o.valor} style={[styles.chip, valor === o.valor && styles.activo]} onPress={() => onCambiar(o.valor)}>
      <Text style={[styles.texto, valor === o.valor && styles.textoActivo]}>{o.texto}</Text>
    </TouchableOpacity>
  ));
  return scroll
    ? <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.fila}>{items}</ScrollView>
    : <View style={[styles.fila, { flexWrap: 'wrap' }]}>{items}</View>;
}

const styles = StyleSheet.create({
  fila: { flexDirection: 'row', gap: Spacing.xs, marginBottom: Spacing.md },
  chip: { paddingVertical: 6, paddingHorizontal: Spacing.md, borderRadius: Radius.full, borderWidth: 1,
          borderColor: Colors.gray200, backgroundColor: Colors.white },
  activo: { borderColor: Colors.primary, backgroundColor: Colors.primary },
  texto: { fontSize: Typography.sm, color: Colors.textPrimary },
  textoActivo: { color: Colors.white, fontWeight: '600' },
});
