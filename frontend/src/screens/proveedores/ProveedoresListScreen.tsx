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
import { useAuthStore } from '../../store/authStore';
import type { Pendientes } from '../../types/compras';
import { SaldoBadge } from '../../components/common/SaldoBadge';
import { useRealtimeStore } from '../../store/realtimeStore';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { Ayuda } from '../../components/common/Ayuda';

// Definido fuera del componente para evitar recreación en cada render
// [v2.2] Los empleados solo ven la lista (sin saldo ni acceso a la ficha).
const ProveedorItem = memo(({ item, onPress, esAdmin }: { item: any; onPress: (id: string) => void; esAdmin: boolean }) => (
  <TouchableOpacity style={styles.card} onPress={() => onPress(item.id)} activeOpacity={0.7} disabled={!esAdmin}>
    <View style={[styles.avatar, { backgroundColor: Colors.warningLight }]}>
      <Text style={[styles.avatarText, { color: Colors.warning }]}>{item.nombre.charAt(0).toUpperCase()}</Text>
    </View>
    <View style={styles.info}>
      <Text style={styles.nombre} numberOfLines={1}>{item.nombre}</Text>
      {item.celular && <Text style={styles.celular}>{item.celular}</Text>}
      {item.ruc && <Text style={styles.codigo}>{item.ruc}</Text>}
      <Text style={styles.codigo}>{item.codigo}</Text>
    </View>
    {esAdmin && item.saldo !== null && item.saldo !== undefined && <SaldoBadge monto={item.saldo} size="sm" />}
  </TouchableOpacity>
));

export default function ProveedoresListScreen() {
  const router = useRouter();
  const [proveedores, setProveedores] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [alertasPago, setAlertasPago] = useState(0);
  const [pend, setPend] = useState<Pendientes | null>(null);
  const esAdmin = useAuthStore((s) => s.usuario?.es_admin ?? false);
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
      if (esAdmin) {
        comprasApi.pendientes().then((r) => { setPend(r.data); setAlertasPago(r.data.pagos_vencidos + r.data.pagos_por_vencer); }).catch(() => {});
      }
    }, [search, esAdmin])
  );

  const irAPerfil = useCallback((id: string) => {
    router.push({ pathname: '/proveedores/[id]', params: { id } });
  }, [router]);

  const renderItem = useCallback(({ item }: { item: any }) => (
    <ProveedorItem item={item} onPress={irAPerfil} esAdmin={esAdmin} />
  ), [irAPerfil, esAdmin]);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <View>
          <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.title, { flexShrink: 1 }]} numberOfLines={2}>Proveedores</Text><Ayuda id="proveedores" /></View>
          <Text style={styles.subtitle}>{esAdmin ? 'Compras y pagos' : 'Lista de proveedores'}</Text>
        </View>
        {esAdmin && <View style={{ flexDirection: 'row', gap: Spacing.sm }}>
          {/* [v2.2] Cuentas por pagar: alertas de vencimiento */}
          <TouchableOpacity style={[styles.addBtn, { backgroundColor: Colors.primary }]} onPress={() => router.push('/cuentas-por-pagar')}>
            <Ionicons name="wallet-outline" size={moderateScale(20)} color={Colors.white} />
            {alertasPago > 0 && <View style={styles.badgeAlerta}><Text style={styles.badgeAlertaTexto}>{alertasPago > 9 ? '9+' : alertasPago}</Text></View>}
          </TouchableOpacity>
          <TouchableOpacity style={styles.addBtn} onPress={() => router.push('/proveedores/nuevo')}>
            <Ionicons name="add" size={moderateScale(22)} color={Colors.white} />
          </TouchableOpacity>
        </View>}
      </View>
      {esAdmin && (
        <>
          <TouchableOpacity style={styles.atajo} onPress={() => router.push('/compras/nueva')}>
            <Ionicons name="receipt-outline" size={18} color={Colors.primary} />
            <Text style={styles.atajoTexto}>Registrar compra (boleta o factura)</Text>
            <Ionicons name="chevron-forward" size={16} color={Colors.gray400} />
          </TouchableOpacity>
          {/* [v2.2] Tarjeta "Pendientes": lo que falta sincronizar o pagar */}
          {pend && (pend.compras_sin_productos + pend.productos_sin_precio + pend.pagos_vencidos + pend.pagos_por_vencer) > 0 && (
            <View style={styles.pendientes}>
              <Text style={styles.pendTitulo}>Pendientes</Text>
              {pend.compras_sin_productos > 0 && (
                <TouchableOpacity style={styles.pendFila} onPress={() => router.push('/compras/sin-productos')}>
                  <Ionicons name="cube-outline" size={16} color={Colors.primary} />
                  <Text style={styles.pendTexto}>{pend.compras_sin_productos} compra(s) sin productos en el inventario</Text>
                  <Ionicons name="chevron-forward" size={14} color={Colors.gray400} />
                </TouchableOpacity>
              )}
              {pend.productos_sin_precio > 0 && (
                <TouchableOpacity style={styles.pendFila} onPress={() => router.push('/precios-pendientes')}>
                  <Ionicons name="lock-closed-outline" size={16} color={Colors.warning} />
                  <Text style={styles.pendTexto}>{pend.productos_sin_precio} producto(s) bloqueado(s) sin precio de venta</Text>
                  <Ionicons name="chevron-forward" size={14} color={Colors.gray400} />
                </TouchableOpacity>
              )}
              {pend.pagos_vencidos + pend.pagos_por_vencer > 0 && (
                <TouchableOpacity style={styles.pendFila} onPress={() => router.push('/cuentas-por-pagar')}>
                  <Ionicons name="time-outline" size={16} color={pend.pagos_vencidos ? Colors.danger : Colors.warning} />
                  <Text style={styles.pendTexto}>
                    {pend.pagos_vencidos ? `${pend.pagos_vencidos} pago(s) vencido(s)` : ''}{pend.pagos_vencidos && pend.pagos_por_vencer ? ' · ' : ''}
                    {pend.pagos_por_vencer ? `${pend.pagos_por_vencer} por vencer` : ''}
                  </Text>
                  <Ionicons name="chevron-forward" size={14} color={Colors.gray400} />
                </TouchableOpacity>
              )}
            </View>
          )}
        </>
      )}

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
  pendientes: { marginHorizontal: Spacing.base, marginBottom: Spacing.md, backgroundColor: Colors.white, borderRadius: Radius.lg,
                padding: Spacing.md, borderLeftWidth: 3, borderLeftColor: Colors.warning, gap: Spacing.xs },
  pendTitulo: { fontSize: Typography.sm, fontWeight: '700', color: Colors.textPrimary },
  pendFila: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, paddingVertical: 4 },
  pendTexto: { flex: 1, fontSize: Typography.sm, color: Colors.textPrimary },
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
