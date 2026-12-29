/** [v2.2] Buscar y elegir un producto del inventario (para una línea de compra). */
import React, { useEffect, useState } from 'react';
import {
  View, Text, TextInput, FlatList, TouchableOpacity, StyleSheet, ActivityIndicator,
} from 'react-native';
import { Modal } from '../common/Modal';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { inventarioApi } from '../../services/api';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';

export interface ProductoElegido { id: string; nombre: string; factor_conversion: number; unidad_compra: string; unidad_venta: string; costo_promedio: number; stock_actual: number; precio_venta: number; precio_pendiente?: boolean }

export const SelectorProducto: React.FC<{
  visible: boolean; onCerrar: () => void; onElegir: (p: ProductoElegido) => void; busquedaInicial?: string;
}> = ({ visible, onCerrar, onElegir, busquedaInicial }) => {
  const [q, setQ] = useState('');
  const [lista, setLista] = useState<ProductoElegido[]>([]);
  const [cargando, setCargando] = useState(false);

  useEffect(() => { if (visible) setQ((busquedaInicial || '').split(' ').slice(0, 2).join(' ')); }, [visible]);
  useEffect(() => {
    if (!visible) return;
    const t = setTimeout(async () => {
      setCargando(true);
      try { setLista((await inventarioApi.listarProductos(q || undefined)).data); } catch { setLista([]); }
      finally { setCargando(false); }
    }, 250);
    return () => clearTimeout(t);
  }, [q, visible]);

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet" onRequestClose={onCerrar}>
      <SafeAreaView style={styles.safe} edges={['top']}>
        <View style={styles.header}>
          <TouchableOpacity onPress={onCerrar}><Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} /></TouchableOpacity>
          <Text style={styles.titulo}>Elegir producto</Text>
          <View style={{ width: moderateScale(24) }} />
        </View>
        <View style={styles.buscador}>
          <Ionicons name="search" size={18} color={Colors.textSecondary} />
          <TextInput style={styles.input} value={q} onChangeText={setQ} placeholder="Buscar en tu inventario"
            placeholderTextColor={Colors.gray400} autoFocus />
        </View>
        {cargando && <ActivityIndicator color={Colors.primary} style={{ marginTop: Spacing.md }} />}
        <FlatList
          data={lista}
          keyExtractor={(p) => p.id}
          keyboardShouldPersistTaps="handled"
          ListEmptyComponent={!cargando ? <Text style={styles.vacio}>No hay productos con ese nombre. Créalo primero en Inventario.</Text> : null}
          renderItem={({ item }) => (
            <TouchableOpacity style={styles.item} onPress={() => { onElegir(item); onCerrar(); }}>
              <Text style={styles.nombre}>{item.nombre}</Text>
              <Text style={styles.detalle}>
                Stock {Number(item.stock_actual || 0).toLocaleString('es-PE')} {item.unidad_venta}
                {item.factor_conversion && item.factor_conversion !== 1 ? ` · ${item.unidad_compra} de ${item.factor_conversion}` : ''}
              </Text>
            </TouchableOpacity>
          )}
        />
      </SafeAreaView>
    </Modal>
  );
};

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: Spacing.md },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  buscador: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, marginHorizontal: Spacing.md, paddingHorizontal: Spacing.md,
              borderRadius: Radius.md, borderWidth: 1, borderColor: Colors.gray200, backgroundColor: Colors.white },
  input: { flex: 1, paddingVertical: Spacing.sm, fontSize: Typography.base, color: Colors.textPrimary },
  item: { paddingVertical: Spacing.sm, paddingHorizontal: Spacing.md, borderBottomWidth: 1, borderBottomColor: Colors.gray100 },
  nombre: { fontSize: Typography.base, color: Colors.textPrimary, fontWeight: '600' },
  detalle: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: 2 },
  vacio: { textAlign: 'center', color: Colors.textSecondary, margin: Spacing.lg },
});
