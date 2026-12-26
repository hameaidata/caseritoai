import React, { useState, useEffect, useCallback, memo } from 'react';
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  RefreshControl, ActivityIndicator,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import Toast from 'react-native-toast-message';

import { ventasApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { useRealtimeStore } from '../../store/realtimeStore';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { Ayuda } from '../../components/common/Ayuda';

const METODO_ICON: Record<string, string> = {
  EFECTIVO: 'cash-outline',
  YAPE:     'phone-portrait-outline',
  PLIN:     'phone-portrait-outline',
  IZIPAY:   'card-outline',
  TARJETA:  'card-outline',
  MIXTO:    'wallet-outline',
};

const TIPO_COLOR: Record<string, string> = {
  CONTADO: Colors.secondary,
  CREDITO: Colors.danger,
};

interface Venta {
  id: string;
  codigo: string;
  tipo_pago: string;
  metodo_pago: string | null;
  total: number;
  estado: string;
  created_at: string;
  detalles: { descripcion: string }[];
  // [v2.2]
  pagos?: { metodo: string; monto: number }[];
  corregida?: boolean;
  anulacion_solicitada?: boolean;
  monto_fiado?: number;
}

const NOMBRE_METODO: Record<string, string> = { EFECTIVO: 'Efectivo', YAPE: 'Yape', PLIN: 'Plin', IZIPAY: 'Izipay', TARJETA: 'Tarjeta', FIADO: 'Fiado', MIXTO: 'Mixto' };

const VentaItem = memo(({ item, onPress }: { item: Venta; onPress: (id: string) => void }) => (
  <TouchableOpacity style={styles.card} onPress={() => onPress(item.id)} activeOpacity={0.7}>
    <View style={[styles.tipoBadge, { backgroundColor: TIPO_COLOR[item.tipo_pago] + '22' }]}>
      <Text style={[styles.tipoBadgeText, { color: TIPO_COLOR[item.tipo_pago] }]}>
        {item.tipo_pago === 'CONTADO' ? 'Contado' : 'Crédito'}
      </Text>
    </View>
    <View style={styles.info}>
      <View style={styles.row}>
        <Text style={styles.codigo}>{item.codigo}</Text>
        {item.metodo_pago && (
          <Ionicons name={METODO_ICON[item.metodo_pago] as any || 'cash-outline'} size={moderateScale(14)} color={Colors.gray400} />
        )}
      </View>
      <Text style={styles.items} numberOfLines={1}>
        {item.detalles?.map((d: any) => d.descripcion).join(' · ') || '—'}
      </Text>
      <Text style={styles.fecha}>
        {format(new Date(item.created_at), "d MMM · HH:mm", { locale: es })}
        {item.pagos && item.pagos.length ? ` · ${item.pagos.map((p) => NOMBRE_METODO[p.metodo] || p.metodo).join(' + ')}` : ''}
      </Text>
      {(item.corregida || item.anulacion_solicitada) && (
        <Text style={[styles.fecha, { color: item.anulacion_solicitada ? Colors.danger : Colors.warning, fontWeight: '700' }]}>
          {item.anulacion_solicitada ? 'Anulación solicitada' : 'Corregida'}
        </Text>
      )}
    </View>
    <Text style={styles.total}>S/{parseFloat(String(item.total)).toFixed(2)}</Text>
  </TouchableOpacity>
));

export default function VentasScreen() {
  const router = useRouter();
  const [ventas, setVentas] = useState<Venta[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [totalHoy, setTotalHoy] = useState(0);
  const esAdmin = useAuthStore((st) => st.usuario?.es_admin ?? false);

  const cargar = useCallback(async () => {
    try {
      const res = await ventasApi.listar();
      const data: Venta[] = res.data;
      setVentas(data);
      // Calcular total del día
      const hoy = new Date().toDateString();
      const tot = data
        .filter(v => new Date(v.created_at).toDateString() === hoy && v.estado === 'ACTIVA')
        .reduce((s, v) => s + parseFloat(String(v.total)), 0);
      setTotalHoy(tot);
    } catch {
      Toast.show({ type: 'error', text1: 'Error al cargar ventas' });
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { cargar(); }, []);

  // Tiempo real: si otro dispositivo registra una venta, la lista y el
  // total del día se refrescan solos. OJO: depende del WebSocket (infra
  // de AWS aun no desplegada - ver README_DEPLOY.md seccion 14), por eso
  // el useFocusEffect de abajo es el que de verdad resuelve "no veo la
  // venta que acabo de registrar" en este mismo dispositivo mientras esa
  // infra no este lista.
  const ultimoEvento = useRealtimeStore((s) => s.ultimoEvento);
  useEffect(() => {
    if (!ultimoEvento) return;
    if (['venta_creada', 'venta_corregida', 'anulacion_solicitada'].includes(ultimoEvento.tipo)) {
      cargar();
    }
  }, [ultimoEvento]);

  // Refresca la lista y el total del dia cada vez que esta pantalla
  // vuelve a tener foco (ej. al volver de "Nueva venta") - sin esto, solo
  // cargaba datos al montarse y la venta recien registrada no aparecia
  // hasta recargar la app entera a mano.
  useFocusEffect(
    useCallback(() => {
      cargar();
    }, [])
  );

  const irAVenta = useCallback((id: string) => {
    router.push({ pathname: '/ventas/[id]', params: { id } });
  }, [router]);

  const renderItem = useCallback(({ item }: { item: Venta }) => (
    <VentaItem item={item} onPress={irAVenta} />
  ), [irAVenta]);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <View>
          <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.title, { flexShrink: 1 }]} numberOfLines={2}>Ventas</Text><Ayuda id="ventas" /></View>
          <Text style={styles.subtitle}>Caja rápida · pago dividido y fiado</Text>
        </View>
        <TouchableOpacity style={styles.addBtn} onPress={() => router.push('/ventas/nueva')}>
          <Ionicons name="add" size={moderateScale(22)} color={Colors.white} />
        </TouchableOpacity>
      </View>

      {/* [v2.2] Solicitudes de anulación pendientes (administrador) */}
      {esAdmin && ventas.some((v) => v.anulacion_solicitada) && (
        <TouchableOpacity style={styles.solicitudes} onPress={() => {
          const v = ventas.find((x) => x.anulacion_solicitada);
          if (v) irAVenta(v.id);
        }}>
          <Ionicons name="hand-left-outline" size={18} color={Colors.danger} />
          <Text style={styles.solicitudesTexto}>
            {ventas.filter((v) => v.anulacion_solicitada).length} venta(s) con solicitud de anulación · revisar
          </Text>
          <Ionicons name="chevron-forward" size={16} color={Colors.danger} />
        </TouchableOpacity>
      )}

      {/* Resumen del día */}
      <View style={styles.resumenRow}>
        <View style={styles.resumenCard}>
          <Text style={styles.resumenLabel}>Ventas hoy</Text>
          <Text style={styles.resumenVal}>S/{totalHoy.toFixed(2)}</Text>
        </View>
        <View style={styles.resumenCard}>
          <Text style={styles.resumenLabel}>Registros</Text>
          <Text style={styles.resumenVal}>{ventas.filter(v => new Date(v.created_at).toDateString() === new Date().toDateString()).length}</Text>
        </View>
      </View>

      {loading ? (
        <ActivityIndicator style={{ flex: 1 }} color={Colors.secondary} size="large" />
      ) : (
        <FlatList
          data={ventas}
          keyExtractor={(item) => item.id}
          renderItem={renderItem}
          contentContainerStyle={styles.list}
          showsVerticalScrollIndicator={false}
          removeClippedSubviews
          maxToRenderPerBatch={10}
          initialNumToRender={12}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={() => { setRefreshing(true); cargar(); }}
              colors={[Colors.secondary]}
              tintColor={Colors.secondary}
            />
          }
          ListEmptyComponent={
            <View style={styles.empty}>
              <Text style={styles.emptyEmoji}>🧾</Text>
              <Text style={styles.emptyTitle}>Sin ventas aún</Text>
              <Text style={styles.emptyHint}>Toca + para registrar tu primera venta</Text>
            </View>
          }
        />
      )}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  solicitudes: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginHorizontal: Spacing.base, marginBottom: Spacing.sm,
                 padding: Spacing.md, borderRadius: Radius.lg, backgroundColor: Colors.dangerLight },
  solicitudesTexto: { flex: 1, color: Colors.danger, fontWeight: '700', fontSize: Typography.sm },
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  title: { fontSize: Typography['2xl'], fontWeight: Typography.bold, color: Colors.textPrimary },
  subtitle: { fontSize: Typography.xs, color: Colors.secondary, fontWeight: Typography.medium },
  addBtn: { width: moderateScale(40), height: moderateScale(40), borderRadius: Radius.full, backgroundColor: Colors.secondary, alignItems: 'center', justifyContent: 'center' },
  resumenRow: { flexDirection: 'row', gap: Spacing.sm, marginHorizontal: Spacing.base, marginBottom: Spacing.md },
  resumenCard: { flex: 1, backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, borderWidth: 1, borderColor: Colors.border, alignItems: 'center' },
  resumenLabel: { fontSize: Typography.xs, color: Colors.textSecondary },
  resumenVal: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary },
  list: { paddingHorizontal: Spacing.base, paddingBottom: Spacing.xl },
  card: { flexDirection: 'row', alignItems: 'center', backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, marginBottom: Spacing.sm, borderWidth: 1, borderColor: Colors.border, ...Shadow.sm, gap: Spacing.md },
  tipoBadge: { paddingHorizontal: Spacing.sm, paddingVertical: Spacing.xs, borderRadius: Radius.md },
  tipoBadgeText: { fontSize: Typography.xs, fontWeight: Typography.bold },
  info: { flex: 1 },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs },
  codigo: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textPrimary },
  items: { fontSize: Typography.xs, color: Colors.textSecondary, marginTop: 1 },
  fecha: { fontSize: Typography.xs, color: Colors.gray400, marginTop: 1 },
  total: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary },
  empty: { alignItems: 'center', paddingTop: Spacing['4xl'] },
  emptyEmoji: { fontSize: moderateScale(48), marginBottom: Spacing.base },
  emptyTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  emptyHint: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center', marginTop: Spacing.sm },
});
