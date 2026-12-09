/** [v2.1] Selector de país del negocio (PE, CL, BO, CO). Perú por defecto. */
import React from 'react';
import { View, Text, TouchableOpacity, StyleSheet } from 'react-native';
import { PAISES, CodigoPais } from '../../utils/ruc';
import { Colors, Typography, Spacing, Radius } from '../../theme';

export const SelectorPais: React.FC<{ valor: CodigoPais; onCambiar: (p: CodigoPais) => void }> = ({ valor, onCambiar }) => (
  <View style={styles.fila}>
    {PAISES.map((p) => (
      <TouchableOpacity key={p.codigo} style={[styles.pais, valor === p.codigo && styles.activo]} onPress={() => onCambiar(p.codigo)}>
        <Text style={[styles.texto, valor === p.codigo && styles.textoActivo]}>{p.nombre}</Text>
      </TouchableOpacity>
    ))}
  </View>
);

const styles = StyleSheet.create({
  fila: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.xs, marginBottom: Spacing.md },
  pais: { paddingVertical: Spacing.xs, paddingHorizontal: Spacing.md, borderRadius: Radius.full, borderWidth: 1, borderColor: Colors.gray200 },
  activo: { borderColor: Colors.primary, backgroundColor: Colors.primary },
  texto: { fontSize: Typography.sm, color: Colors.textPrimary },
  textoActivo: { color: Colors.white, fontWeight: '600' },
});
