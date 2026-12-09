import React, { useState, useEffect, useCallback, memo } from 'react';
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  TextInput, RefreshControl, ActivityIndicator,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { proveedoresApi, comprasApi } from '../../services/api';
import { SaldoBadge } from '../../components/common/SaldoBadge';
import { useRealtimeStore } from '../../store/realtimeStore';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';

// Definido fuera del componente para evitar recreación en cada render
const ProveedorItem = memo(({ item, onPress }: { item: any; onPress: (id: string) => void }) => (
  <TouchableOpacity style={styles.card} onPress={() => onPress(item.id)} activeOpacity={0.7}>
    <View style={[styles.avatar, { backgroundColor: Colors.warningLight }]}>
      <Text style={[styles.avatarText, { color: Colors.warning }]}>{item.nombre.charAt(0).toUpperCase()}</Text>
    </View>
    <View style={styles.info}>
      <Text style={styles.nombre} numberOfLines={1}>{item.nombre}</Text>
      {item.celular && <Text style={styles.celular}>{item.celular}</Text>}
      {item.ruc && <Text style={styles.codigo}>RUC: {item.ruc}</Text>}
      <Text style={styles.codigo}>{item.codigo}</Text>
    </View>
    <SaldoBadge monto={item.saldo} size="sm" />
  </TouchableOpacity>
));

export default function ProveedoresListScreen() {
  const router = useRouter();
  const [proveedores, setProveedores] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [alertasPago, setAlertasPago] = useState(0);
  const [search, setSearch] = useState('');

  const cargar = useCallback(async (q?: string) => {
    try {
      const res = await proveedoresApi.listar(q);
      setProveedores(res.data);
    } catch {
      Toast.show({ type: 'error', text1: 'Error al cargar proveedores' });
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { cargar(); }, []);

  useEffect(() => {
    const t = setTimeout(() => cargar(search), 400);
    return () => clearTimeout(t);
  }, [search]);

  // Tiempo real: si otro dispositivo crea un proveedor o registra una
  // compra/pago, esta lista (saldos incluidos) se refresca sola. OJO:
  // depende del WebSocket (infra de AWS aun no desplegada - ver
  // README_DEPLOY.md seccion 14), por eso el useFocusEffect de abajo es
  // el que de verdad resuelve "no veo lo que acabo de crear/editar" en
  // este mismo dispositivo mientras esa infra no este lista.
  const ultimoEvento = useRealtimeStore((s) => s.ultimoEvento);
  useEffect(() => {
    if (!ultimoEvento) return;
    if (ultimoEvento.tipo === 'proveedor_creado' || ultimoEvento.tipo === 'movimiento_proveedor_creado') {
      cargar(search);
    }
  }, [ultimoEvento]);

  // Refresca la lista cada vez que esta pantalla vuelve a tener foco (ej.
  // al volver de "Nuevo proveedor" o de su perfil tras editarlo o
  // registrar un movimiento) - sin esto, la lista solo cargaba datos al
  // montarse y no se enteraba de lo recien creado/editado hasta recargar
  // la app entera a mano.
  useFocusEffect(
    useCallback(() => {
      cargar(search);
      comprasApi.cuentasPorPagar().then((r) => setAlertasPago(r.data.alertas.length)).catch(() => {});
    }, [search])
  );

  const irAPerfil = useCallback((id: string) => {
    router.push({ pathname: '/proveedores/[id]', params: { id } });
  }, [router]);

  const renderItem = useCallback(({ item }: { item: any }) => (
    <ProveedorItem item={item} onPress={irAPerfil} />
  ), [irAPerfil]);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <View>
          <Text style={styles.title}>Proveedores</Text>
          <Text style={styles.subtitle}>Compras y pagos</Text>
        </View>
        <View style={{ flexDirection: 'row', gap: Spacing.sm }}>
          {/* [v2.2] Cuentas por pagar: alertas de vencimiento */}
          <TouchableOpacity style={[styles.addBtn, { backgroundColor: Colors.primary }]} onPress={() => router.push('/cuentas-por-pagar')}>
            <Ionicons name="wallet-outline" size={moderateScale(20)} color={Colors.white} />
            {alertasPago > 0 && <View style={styles.badgeAlerta}><Text style={styles.badgeAlertaTexto}>{alertasPago > 9 ? '9+' : alertasPago}</Text></View>}
          </TouchableOpacity>
          <TouchableOpacity style={styles.addBtn} onPress={() => router.push('/proveedores/nuevo')}>
            <Ionicons name="add" size={moderateScale(22)} color={Colors.white} />
          </TouchableOpacity>
        </View>
      </View>
      <TouchableOpacity style={styles.atajo} onPress={() => router.push('/compras/nueva')}>
        <Ionicons name="receipt-outline" size={18} color={Colors.primary} />
        <Text style={styles.atajoTexto}>Registrar compra (boleta o factura)</Text>
        <Ionicons name="chevron-forward" size={16} color={Colors.gray400} />
      </TouchableOpacity>

      <View style={styles.searchBox}>
        <Ionicons name="search" size={moderateScale(18)} color={Colors.gray400} />
        <TextInput
          style={styles.searchInput}
          placeholder="Buscar proveedor..."
          placeholderTextColor={Colors.gray400}
          value={search}
          onChangeText={setSearch}
        />
      </View>

      {loading ? (
        <ActivityIndicator style={{ flex: 1 }} color={Colors.primary} size="large" />
      ) : (
        <FlatList
          data={proveedores}
          keyExtractor={(item) => item.id}
          renderItem={renderItem}
          contentContainerStyle={styles.list}
          showsVerticalScrollIndicator={false}
          removeClippedSubviews={true}
          maxToRenderPerBatch={10}
          initialNumToRender={12}
          windowSize={5}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); cargar(search); }} colors={[Colors.primary]} />}
          ListEmptyComponent={
            <View style={styles.empty}>
              <Text style={styles.emptyEmoji}>🏭</Text>
              <Text style={styles.emptyTitle}>Sin proveedores aún</Text>
              <Text style={styles.emptyHint}>Agrega tu primer proveedor con el botón +</Text>
            </View>
          }
        />
      )}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  title: { fontSize: Typography['2xl'], fontWeight: Typography.bold, color: Colors.textPrimary },
  subtitle: { fontSize: Typography.xs, color: Colors.warning, fontWeight: Typography.medium },
  badgeAlerta: { position: 'absolute', top: -4, right: -4, minWidth: 18, height: 18, borderRadius: 9, backgroundColor: Colors.danger, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 3 },
  badgeAlertaTexto: { color: Colors.white, fontSize: 10, fontWeight: '700' },
  atajo: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginHorizontal: Spacing.base, marginBottom: Spacing.md, padding: Spacing.md, backgroundColor: Colors.white, borderRadius: Radius.lg, borderWidth: 1, borderColor: Colors.border },
  atajoTexto: { flex: 1, color: Colors.primary, fontWeight: '600', fontSize: Typography.sm },
  addBtn: { width: moderateScale(40), height: moderateScale(40), borderRadius: Radius.full, backgroundColor: Colors.warning, alignItems: 'center', justifyContent: 'center' },
  searchBox: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginHorizontal: Spacing.base, marginBottom: Spacing.md, backgroundColor: Colors.white, borderRadius: Radius.lg, paddingHorizontal: Spacing.md, borderWidth: 1, borderColor: Colors.border, height: moderateScale(46) },
  searchInput: { flex: 1, fontSize: Typography.base, color: Colors.textPrimary },
  list: { paddingHorizontal: Spacing.base, paddingBottom: Spacing.xl },
  card: { flexDirection: 'row', alignItems: 'center', backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, marginBottom: Spacing.sm, borderWidth: 1, borderColor: Colors.border, ...Shadow.sm },
  avatar: { width: moderateScale(44), height: moderateScale(44), borderRadius: Radius.full, alignItems: 'center', justifyContent: 'center', marginRight: Spacing.md },
  avatarText: { fontSize: Typography.lg, fontWeight: Typography.bold },
  info: { flex: 1, marginRight: Spacing.sm },
  nombre: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.textPrimary },
  celular: { fontSize: Typography.sm, color: Colors.textSecondary },
  codigo: { fontSize: Typography.xs, color: Colors.gray400 },
  empty: { alignItems: 'center', paddingTop: Spacing['4xl'] },
  emptyEmoji: { fontSize: moderateScale(48), marginBottom: Spacing.base },
  emptyTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  emptyHint: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center', marginTop: Spacing.sm },
});
