/**
 * [v2.2] Ícono de ayuda (!) pequeño junto al título de cada pantalla o sección.
 * Al tocarlo explica en pocas líneas cómo se usa esa parte. Textos: src/ayuda/contenido.ts
 */
import React, { useState } from 'react';
import { View, Text, Modal, TouchableOpacity, Pressable, StyleSheet, StyleProp, ViewStyle } from 'react-native';
import { Ionicons } from '@expo/vector-icons';

import { AYUDA } from '../../ayuda/contenido';
import { Colors, Typography, Spacing, Radius } from '../../theme';

interface Props { id: string; size?: number; style?: StyleProp<ViewStyle> }

export const Ayuda: React.FC<Props> = ({ id, size = 17, style }) => {
  const [abierto, setAbierto] = useState(false);
  const tema = AYUDA[id];
  if (!tema) return null;
  return (
    <>
      <TouchableOpacity onPress={() => setAbierto(true)} hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
        accessibilityRole="button" accessibilityLabel={`Ayuda: ${tema.titulo}`} style={[styles.boton, style]}>
        <Ionicons name="alert-circle-outline" size={size} color={Colors.primary} style={{ opacity: 0.75 }} />
      </TouchableOpacity>
      <Modal visible={abierto} transparent animationType="fade" onRequestClose={() => setAbierto(false)}>
        <Pressable style={styles.fondo} onPress={() => setAbierto(false)}>
          <Pressable style={styles.hoja} onPress={() => {}}>
            <View style={styles.cabecera}>
              <Ionicons name="alert-circle" size={22} color={Colors.primary} />
              <Text style={styles.titulo}>{tema.titulo}</Text>
            </View>
            {tema.puntos.map((p, i) => (
              <View key={i} style={styles.punto}>
                <Text style={styles.vineta}>{i + 1}</Text>
                <Text style={styles.texto}>{p}</Text>
              </View>
            ))}
            <TouchableOpacity style={styles.ok} onPress={() => setAbierto(false)}>
              <Text style={styles.okTexto}>Entendido</Text>
            </TouchableOpacity>
          </Pressable>
        </Pressable>
      </Modal>
    </>
  );
};

const styles = StyleSheet.create({
  boton: { marginLeft: 6, justifyContent: 'center' },
  fondo: { flex: 1, backgroundColor: 'rgba(0,0,0,0.4)', justifyContent: 'center', padding: Spacing.lg },
  hoja: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.md },
  cabecera: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginBottom: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary, flex: 1 },
  punto: { flexDirection: 'row', gap: Spacing.sm, marginBottom: Spacing.sm, alignItems: 'flex-start' },
  vineta: { width: 20, height: 20, borderRadius: 10, backgroundColor: Colors.primaryLight, color: Colors.primary, textAlign: 'center',
            lineHeight: 20, fontSize: 12, fontWeight: '700', overflow: 'hidden' },
  texto: { flex: 1, fontSize: Typography.sm, color: Colors.textPrimary, lineHeight: 20 },
  ok: { backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.sm + 2, alignItems: 'center', marginTop: Spacing.sm },
  okTexto: { color: Colors.white, fontWeight: '700', fontSize: Typography.base },
});
