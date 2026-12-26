/**
 * [v2.2] "¿Qué producto llegó?": se escribe y aparecen los productos del
 * inventario al instante. Si no existe, se ofrece crearlo con ese nombre.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet } from 'react-native';
import { Ionicons } from '@expo/vector-icons';

import { catalogoEnMemoria, refrescarCatalogo } from '../../services/catalogoCache';
import { normalizarTexto } from '../../utils/matchProducto';
import { Colors, Typography, Spacing, Radius } from '../../theme';
import type { ProductoElegido } from './SelectorProducto';

interface Props {
  texto: string;
  onTexto: (t: string) => void;
  onElegir: (p: ProductoElegido) => void;
  onNuevo: (nombre: string) => void;
  onVerLista: () => void;
  aviso?: string | null;
}

export const BuscadorProductoLinea: React.FC<Props> = ({ texto, onTexto, onElegir, onNuevo, onVerLista, aviso }) => {
  const [catalogo, setCatalogo] = useState<any[]>(catalogoEnMemoria());
  useEffect(() => { refrescarCatalogo().then(setCatalogo); }, []);

  const indice = useMemo(() => catalogo.map((p) => ({ p, n: normalizarTexto(p.nombre) })), [catalogo]);
  const sugeridos = useMemo(() => {
    const q = normalizarTexto(texto);
    if (q.length < 2) return [];
    const palabras = q.split(' ');
    return indice.filter((e) => palabras.every((w) => e.n.includes(w)))
      .sort((a, b) => (a.n.startsWith(q) ? 0 : 1) - (b.n.startsWith(q) ? 0 : 1) || a.p.nombre.localeCompare(b.p.nombre))
      .slice(0, 6).map((e) => e.p);
  }, [texto, indice]);

  const exacto = sugeridos.some((p) => normalizarTexto(p.nombre) === normalizarTexto(texto));

  return (
    <View>
      <Text style={styles.label}>¿Qué producto llegó?</Text>
      <View style={styles.caja}>
        <Ionicons name="search" size={18} color={Colors.gray400} />
        <TextInput style={styles.input} value={texto} onChangeText={onTexto} autoFocus={!texto}
          placeholder="Escribe el nombre, ej. Inca Kola 500" placeholderTextColor={Colors.gray400} />
      </View>
      {aviso ? <Text style={[styles.ayuda, { color: Colors.warning }]}>{aviso}</Text> : (
        <Text style={styles.ayuda}>Si ya está en tu inventario, elígelo y se llena todo solo (unidades, último costo y precio).</Text>
      )}
      {sugeridos.map((p) => (
        <TouchableOpacity key={p.id} style={styles.opcion} onPress={() => onElegir({
          id: p.id, nombre: p.nombre, factor_conversion: Number(p.factor_conversion || 1), unidad_compra: p.unidad_compra,
          unidad_venta: p.unidad_venta, costo_promedio: Number(p.costo_promedio || 0), stock_actual: Number(p.stock_actual || 0),
          precio_venta: Number(p.precio_venta || 0), precio_pendiente: !!p.precio_pendiente,
        })}>
          <Ionicons name="cube-outline" size={18} color={Colors.primary} />
          <View style={{ flex: 1 }}>
            <Text style={styles.nombre} numberOfLines={1}>{p.nombre}</Text>
            <Text style={styles.detalle}>
              Stock {Number(p.stock_actual || 0).toLocaleString('es-PE')} · {p.precio_pendiente ? 'sin precio' : `vende a ${Number(p.precio_venta || 0).toFixed(2)}`}
            </Text>
          </View>
          <Ionicons name="chevron-forward" size={16} color={Colors.gray400} />
        </TouchableOpacity>
      ))}
      <View style={styles.acciones}>
        {texto.trim().length >= 2 && !exacto && (
          <TouchableOpacity style={styles.nuevo} onPress={() => onNuevo(texto.trim())}>
            <Ionicons name="add-circle-outline" size={18} color={Colors.white} />
            <Text style={styles.nuevoTexto} numberOfLines={1}>Es nuevo: crear «{texto.trim()}»</Text>
          </TouchableOpacity>
        )}
        <TouchableOpacity onPress={onVerLista}><Text style={styles.link}>Ver todo el inventario</Text></TouchableOpacity>
      </View>
    </View>
  );
};

const styles = StyleSheet.create({
  label: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: 4, fontWeight: '600' },
  caja: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, borderWidth: 1, borderColor: Colors.primary,
          borderRadius: Radius.md, paddingHorizontal: Spacing.sm, backgroundColor: Colors.white },
  input: { flex: 1, paddingVertical: 10, fontSize: Typography.base, color: Colors.textPrimary },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: 4, marginBottom: Spacing.sm },
  opcion: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, paddingVertical: Spacing.sm,
            borderBottomWidth: 1, borderBottomColor: Colors.gray100 },
  nombre: { fontSize: Typography.base, color: Colors.textPrimary, fontWeight: '600' },
  detalle: { fontSize: Typography.sm, color: Colors.textSecondary },
  acciones: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: Spacing.sm, marginTop: Spacing.sm, flexWrap: 'wrap' },
  nuevo: { flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: Colors.primary, borderRadius: Radius.md,
           paddingHorizontal: Spacing.sm, paddingVertical: 8, flexShrink: 1 },
  nuevoTexto: { color: Colors.white, fontWeight: '700', fontSize: Typography.sm, flexShrink: 1 },
  link: { color: Colors.primary, fontWeight: '700', fontSize: Typography.sm },
});
