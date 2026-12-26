/** [v2.2] Compras registradas solo con el monto (o con productos sin decidir): completarlas sincroniza el inventario. */
import React, { useCallback, useState } from 'react';
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, ActivityIndicator } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter, useFocusEffect } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';

import { comprasApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { useCatalogos } from '../../components/compras/useCatalogos';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { dinero, isoAFecha } from '../../utils/compras';
import type { Compra } from '../../types/compras';
import { Ayuda } from '../../components/common/Ayuda';

export default function ComprasSinProductosScreen() {
  const router = useRouter();
  const { usuario } = useAuthStore();
  const cat = useCatalogos(usuario?.negocio_id);
  const [lista, setLista] = useState<Compra[] | null>(null);
  useFocusEffect(useCallback(() => {
    comprasApi.listar({ inventario: 'PENDIENTE', limite: 200 }).then((r) => setLista(r.data)).catch(() => setLista([]));
  }, []));

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}><Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} /></TouchableOpacity>
        <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.titulo, { flexShrink: 1 }]} numberOfLines={2}>Compras sin productos</Text><Ayuda id="comprasSinProductos" /></View>
        <View style={{ width: moderateScale(22) }} />
      </View>
      <ScrollView contentContainerStyle={styles.scroll}>
        <Text style={styles.ayuda}>Estas compras subieron la deuda pero todavía no el inventario. Ábrelas para agregar lo que llegó o indicar que no llevan mercadería.</Text>
        {lista === null && <ActivityIndicator color={Colors.primary} style={{ marginTop: Spacing.lg }} />}
        {lista?.length === 0 && <Text style={styles.vacio}>No hay compras pendientes de sincronizar. 🎉</Text>}
        {lista?.map((c) => (
          <TouchableOpacity key={c.id} style={styles.card} onPress={() => router.push({ pathname: '/compras/[id]', params: { id: c.id } })}>
            <View style={{ flex: 1 }}>
              <Text style={styles.nombre}>{c.proveedor_nombre}</Text>
              <Text style={styles.ayuda}>{c.comprobante} · {isoAFecha(c.fecha_emision)}{c.lineas_por_asociar ? ` · ${c.lineas_por_asociar} sin decidir` : ' · sin productos'}</Text>
            </View>
            <Text style={styles.monto}>{dinero(c.total, cat)}</Text>
            <Ionicons name="chevron-forward" size={16} color={Colors.gray400} />
          </TouchableOpacity>
        ))}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl * 2 },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary },
  vacio: { textAlign: 'center', color: Colors.textSecondary, marginTop: Spacing.xl },
  card: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.md, marginTop: Spacing.sm, ...Shadow.sm },
  nombre: { fontSize: Typography.base, fontWeight: '600', color: Colors.textPrimary },
  monto: { fontWeight: '700', color: Colors.textPrimary },
});
