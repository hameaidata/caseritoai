import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  Alert, ActivityIndicator, RefreshControl,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import { ventasApi } from '../../src/services/api';
import { useAuthStore } from '../../src/store/authStore';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../src/theme';

const METODO_ICON: Record<string, any> = {
  EFECTIVO: 'cash-outline',
  YAPE: 'qr-code-outline',
  PLIN: 'qr-code-outline',
  IZIPAY: 'card-outline',
  TARJETA: 'card-outline',
  MIXTO: 'swap-horizontal-outline',
};

const METODO_COLOR: Record<string, string> = {
  EFECTIVO: '#16A34A',
  YAPE: '#7C3AED',
  PLIN: '#0EA5E9',
  IZIPAY: '#EA580C',
  TARJETA: '#2563EB',
  MIXTO: Colors.gray600,
};

export default function VentaDetalleScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { usuario } = useAuthStore();
  const esAdmin = usuario?.es_admin ?? false;

  const [venta, setVenta] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const cargar = useCallback(async () => {
    try {
      const res = await ventasApi.obtener(id!);
      setVenta(res.data);
    } catch {
      Alert.alert('Error', 'No se pudo cargar la venta');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [id]);

  useEffect(() => { cargar(); }, [cargar]);

  // Recarga al volver a esta pantalla (ej. si se anuló desde otro
  // dispositivo mientras esta pantalla seguía abierta en segundo plano).
  useFocusEffect(
    useCallback(() => {
      cargar();
    }, [cargar])
  );

  const confirmarAnular = () => {
    if (!esAdmin) return;
    Alert.alert(
      'Anular venta',
      `¿Anular la venta ${venta?.codigo}? Se revertirá el stock y el fiado si aplica.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Anular',
          style: 'destructive',
          onPress: async () => {
            try {
              await ventasApi.anular(id!);
              Alert.alert('Venta anulada', 'El stock fue restaurado', [
                { text: 'OK', onPress: () => router.back() },
              ]);
            } catch (e: any) {
              Alert.alert('Error', e.response?.data?.detail || 'No se pudo anular');
            }
          },
        },
      ]
    );
  };

  if (loading) {
    return (
      <SafeAreaView style={styles.safe} edges={['top']}>
        <View style={styles.loadingBox}>
          <ActivityIndicator size="large" color={Colors.secondary} />
        </View>
      </SafeAreaView>
    );
  }

  if (!venta) {
    return (
      <SafeAreaView style={styles.safe} edges={['top']}>
        <View style={styles.loadingBox}>
          <Text style={{ color: Colors.textSecondary }}>Venta no encontrada</Text>
        </View>
      </SafeAreaView>
    );
  }

  const isAnulada = venta.estado === 'ANULADA';
  const isCredito = venta.tipo_pago === 'CREDITO';
  const total = parseFloat(venta.total || 0);
  const igv = parseFloat(venta.igv || 0);
  const subtotal = parseFloat(venta.subtotal || 0);

  const fecha = new Date(venta.created_at);
  const fechaStr = fecha.toLocaleDateString('es-PE', { day: '2-digit', month: 'short', year: 'numeric' });
  const horaStr = fecha.toLocaleTimeString('es-PE', { hour: '2-digit', minute: '2-digit' });

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      {/* Header */}
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()} style={styles.backBtn}>
          <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <View style={{ flex: 1 }}>
          <Text style={styles.title}>{venta.codigo}</Text>
          <Text style={styles.subtitle}>{fechaStr} · {horaStr}</Text>
        </View>
        {esAdmin && !isAnulada && (
          <TouchableOpacity onPress={confirmarAnular} style={styles.anularBtn}>
            <Ionicons name="close-circle-outline" size={moderateScale(20)} color={Colors.danger} />
            <Text style={styles.anularText}>Anular</Text>
          </TouchableOpacity>
        )}
      </View>

      <ScrollView
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); cargar(); }} colors={[Colors.secondary]} />}
        contentContainerStyle={styles.content}
      >
        {/* Estado / tipo badge */}
        <View style={styles.badgeRow}>
          {isAnulada ? (
            <View style={[styles.badge, { backgroundColor: Colors.danger + '20', borderColor: Colors.danger }]}>
              <Ionicons name="close-circle" size={moderateScale(14)} color={Colors.danger} />
              <Text style={[styles.badgeText, { color: Colors.danger }]}>ANULADA</Text>
            </View>
          ) : (
            <View style={[styles.badge, { backgroundColor: Colors.secondary + '20', borderColor: Colors.secondary }]}>
              <Ionicons name="checkmark-circle" size={moderateScale(14)} color={Colors.secondary} />
              <Text style={[styles.badgeText, { color: Colors.secondary }]}>ACTIVA</Text>
            </View>
          )}

          <View style={[styles.badge, {
            backgroundColor: isCredito ? Colors.danger + '20' : Colors.secondary + '20',
            borderColor: isCredito ? Colors.danger : Colors.secondary,
          }]}>
            <Ionicons
              name={isCredito ? 'time-outline' : 'cash-outline'}
              size={moderateScale(14)}
              color={isCredito ? Colors.danger : Colors.secondary}
            />
            <Text style={[styles.badgeText, { color: isCredito ? Colors.danger : Colors.secondary }]}>
              {venta.tipo_pago}
            </Text>
          </View>

          {venta.metodo_pago && (
            <View style={[styles.badge, {
              backgroundColor: (METODO_COLOR[venta.metodo_pago] || Colors.gray400) + '20',
              borderColor: METODO_COLOR[venta.metodo_pago] || Colors.gray400,
            }]}>
              <Ionicons
                name={METODO_ICON[venta.metodo_pago] || 'card-outline'}
                size={moderateScale(14)}
                color={METODO_COLOR[venta.metodo_pago] || Colors.gray400}
              />
              <Text style={[styles.badgeText, { color: METODO_COLOR[venta.metodo_pago] || Colors.gray400 }]}>
                {venta.metodo_pago}
              </Text>
            </View>
          )}
        </View>

        {/* Cliente (si aplica) */}
        {venta.cliente_nombre && (
          <View style={styles.section}>
            <View style={styles.sectionRow}>
              <Ionicons name="person-outline" size={moderateScale(16)} color={Colors.primary} />
              <Text style={styles.sectionLabel}>Cliente</Text>
            </View>
            <Text style={styles.clienteNombre}>{venta.cliente_nombre}</Text>
            {isCredito && (
              <Text style={styles.creditoHint}>
                <Ionicons name="information-circle-outline" size={moderateScale(12)} color={Colors.primary} /> Venta a crédito — registrada en fiados
              </Text>
            )}
          </View>
        )}

        {/* Detalles / líneas */}
        <View style={styles.section}>
          <View style={styles.sectionRow}>
            <Ionicons name="list-outline" size={moderateScale(16)} color={Colors.secondary} />
            <Text style={styles.sectionLabel}>Productos / servicios</Text>
          </View>

          {(venta.detalles || []).map((det: any, i: number) => (
            <View key={i} style={styles.detRow}>
              <View style={{ flex: 1 }}>
                <Text style={styles.detNombre}>{det.descripcion}</Text>
                <Text style={styles.detUnitario}>
                  {det.cantidad} × S/{parseFloat(det.precio_unitario).toFixed(2)}
                  {parseFloat(det.descuento || 0) > 0 && (
                    <Text style={{ color: Colors.danger }}> (-S/{parseFloat(det.descuento).toFixed(2)})</Text>
                  )}
                </Text>
              </View>
              <Text style={styles.detSubtotal}>S/{parseFloat(det.subtotal).toFixed(2)}</Text>
            </View>
          ))}
        </View>

        {/* Totales */}
        <View style={[styles.section, styles.totalesBox]}>
          <View style={styles.totalRow}>
            <Text style={styles.totalLabel}>Subtotal</Text>
            <Text style={styles.totalVal}>S/{subtotal.toFixed(2)}</Text>
          </View>
          {igv > 0 && (
            <View style={styles.totalRow}>
              <Text style={styles.totalLabel}>IGV (18%)</Text>
              <Text style={styles.totalVal}>S/{igv.toFixed(2)}</Text>
            </View>
          )}
          <View style={[styles.totalRow, styles.totalRowFinal]}>
            <Text style={styles.totalFinalLabel}>TOTAL</Text>
            <Text style={[styles.totalFinalVal, { color: Colors.secondary }]}>S/{total.toFixed(2)}</Text>
          </View>
        </View>

        {/* Notas */}
        {venta.notas && (
          <View style={styles.section}>
            <View style={styles.sectionRow}>
              <Ionicons name="document-text-outline" size={moderateScale(16)} color={Colors.gray400} />
              <Text style={styles.sectionLabel}>Notas</Text>
            </View>
            <Text style={styles.notasText}>{venta.notas}</Text>
          </View>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  loadingBox: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  header: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.sm,
    padding: Spacing.base, borderBottomWidth: 1, borderBottomColor: Colors.border,
    backgroundColor: Colors.white,
  },
  backBtn: { padding: Spacing.xs },
  title: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  subtitle: { fontSize: Typography.xs, color: Colors.textSecondary },
  anularBtn: { flexDirection: 'row', alignItems: 'center', gap: 4, padding: Spacing.sm },
  anularText: { fontSize: Typography.sm, color: Colors.danger, fontWeight: Typography.semibold },
  content: { padding: Spacing.base, gap: Spacing.base },
  badgeRow: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm },
  badge: {
    flexDirection: 'row', alignItems: 'center', gap: 4,
    paddingHorizontal: Spacing.sm, paddingVertical: 4,
    borderRadius: Radius.lg, borderWidth: 1,
  },
  badgeText: { fontSize: Typography.xs, fontWeight: Typography.bold },
  section: {
    backgroundColor: Colors.white, borderRadius: Radius.xl,
    padding: Spacing.base, gap: Spacing.sm, ...Shadow.sm,
  },
  sectionRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs },
  sectionLabel: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textSecondary },
  clienteNombre: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary },
  creditoHint: { fontSize: Typography.xs, color: Colors.primary },
  detRow: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.sm,
    paddingVertical: Spacing.xs, borderBottomWidth: 1, borderBottomColor: Colors.gray100,
  },
  detNombre: { fontSize: Typography.sm, fontWeight: Typography.medium, color: Colors.textPrimary },
  detUnitario: { fontSize: Typography.xs, color: Colors.textSecondary, marginTop: 2 },
  detSubtotal: { fontSize: Typography.sm, fontWeight: Typography.bold, color: Colors.textPrimary },
  totalesBox: { gap: Spacing.xs },
  totalRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  totalLabel: { fontSize: Typography.sm, color: Colors.textSecondary },
  totalVal: { fontSize: Typography.sm, color: Colors.textPrimary, fontWeight: Typography.medium },
  totalRowFinal: {
    borderTopWidth: 1, borderTopColor: Colors.border,
    paddingTop: Spacing.sm, marginTop: Spacing.xs,
  },
  totalFinalLabel: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  totalFinalVal: { fontSize: Typography.xl, fontWeight: Typography.extrabold },
  notasText: { fontSize: Typography.sm, color: Colors.textSecondary, lineHeight: 20 },
});
