/** [v2.2] Cuentas por pagar: cuánto debes, qué vence pronto y qué está vencido, por proveedor. */
import React, { useCallback, useState } from 'react';
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, RefreshControl, ActivityIndicator } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter, useFocusEffect } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';

import { comprasApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { useCatalogos } from '../../components/compras/useCatalogos';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { dinero, isoAFecha, textoVencimiento } from '../../utils/compras';
import type { CuentasPorPagar } from '../../types/compras';
import { Ayuda } from '../../components/common/Ayuda';

export default function CuentasPorPagarScreen() {
  const router = useRouter();
  const { usuario } = useAuthStore();
  const cat = useCatalogos(usuario?.negocio_id);
  const [d, setD] = useState<CuentasPorPagar | null>(null);
  const [refrescando, setRefrescando] = useState(false);

  const cargar = async () => {
    try { setD((await comprasApi.cuentasPorPagar()).data); } catch { /* se mantiene lo anterior */ }
    finally { setRefrescando(false); }
  };
  useFocusEffect(useCallback(() => { cargar(); }, []));

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}><Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} /></TouchableOpacity>
        <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.titulo, { flexShrink: 1 }]} numberOfLines={2}>Cuentas por pagar</Text><Ayuda id="cuentasPorPagar" /></View>
        <TouchableOpacity onPress={() => router.push('/compras/nueva')}><Ionicons name="add" size={moderateScale(24)} color={Colors.primary} /></TouchableOpacity>
      </View>
      {!d ? <ActivityIndicator style={{ marginTop: Spacing.xl }} color={Colors.primary} /> : (
        <ScrollView contentContainerStyle={styles.scroll} refreshControl={<RefreshControl refreshing={refrescando} onRefresh={() => { setRefrescando(true); cargar(); }} />}>
          <View style={styles.totales}>
            <Total titulo="Debes en total" valor={dinero(d.deuda_total, cat)} color={Colors.textPrimary} />
            <Total titulo="Vencido" valor={dinero(d.vencido_total, cat)} color={Colors.danger} />
            <Total titulo="Vence en 7 días" valor={dinero(d.por_vencer_total, cat)} color={Colors.warning} />
          </View>

          <View style={styles.acciones}>
            <TouchableOpacity style={styles.accion} onPress={() => router.push('/compras/nueva')}>
              <Ionicons name="receipt-outline" size={18} color={Colors.primary} /><Text style={styles.accionTexto}>Nueva compra</Text>
            </TouchableOpacity>
            <TouchableOpacity style={styles.accion} onPress={() => router.push('/compras/importar')}>
              <Ionicons name="document-text-outline" size={18} color={Colors.primary} /><Text style={styles.accionTexto}>Desde Excel</Text>
            </TouchableOpacity>
          </View>

          {d.alertas.length > 0 && <Text style={styles.seccion}>Alertas</Text>}
          {d.alertas.map((a) => (
            <TouchableOpacity key={a.compra_id} style={[styles.alerta, { borderLeftColor: a.tipo === 'VENCIDA' ? Colors.danger : Colors.warning }]}
              onPress={() => router.push({ pathname: '/compras/[id]', params: { id: a.compra_id } })}>
              <Ionicons name={a.tipo === 'VENCIDA' ? 'alert-circle' : 'time-outline'} size={20} color={a.tipo === 'VENCIDA' ? Colors.danger : Colors.warning} />
              <View style={{ flex: 1 }}>
                <Text style={styles.nombre}>{a.proveedor_nombre} · {a.comprobante}</Text>
                <Text style={styles.ayuda}>{textoVencimiento(a.dias)} ({isoAFecha(a.fecha_vencimiento)})</Text>
              </View>
              <Text style={styles.monto}>{dinero(a.saldo, cat)}</Text>
            </TouchableOpacity>
          ))}

          <Text style={styles.seccion}>Por proveedor</Text>
          {d.proveedores.length === 0 && <Text style={styles.vacio}>No tienes deudas con comprobantes pendientes. 🎉</Text>}
          {d.proveedores.map((p) => (
            <TouchableOpacity key={p.proveedor_id} style={styles.card} onPress={() => router.push({ pathname: '/proveedores/[id]', params: { id: p.proveedor_id } })}>
              <View style={{ flex: 1 }}>
                <Text style={styles.nombre}>{p.nombre}</Text>
                <Text style={styles.ayuda}>
                  {p.comprobantes_pendientes} comprobante(s){p.proximo_vencimiento ? ` · próximo vence ${isoAFecha(p.proximo_vencimiento)}` : ''}
                </Text>
                {p.vencido > 0 && <Text style={[styles.ayuda, { color: Colors.danger }]}>Vencido: {dinero(p.vencido, cat)}</Text>}
              </View>
              <Text style={styles.monto}>{dinero(p.deuda, cat)}</Text>
            </TouchableOpacity>
          ))}
        </ScrollView>
      )}
    </SafeAreaView>
  );
}

function Total({ titulo, valor, color }: { titulo: string; valor: string; color: string }) {
  return (
    <View style={styles.total}>
      <Text style={styles.ayuda}>{titulo}</Text>
      <Text style={[styles.totalValor, { color }]} numberOfLines={1} adjustsFontSizeToFit>{valor}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl * 2 },
  totales: { flexDirection: 'row', gap: Spacing.xs },
  total: { flex: 1, backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.sm, ...Shadow.sm },
  totalValor: { fontSize: Typography.base, fontWeight: '700', marginTop: 2 },
  acciones: { flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.md },
  accion: { flex: 1, flexDirection: 'row', gap: Spacing.xs, alignItems: 'center', justifyContent: 'center', paddingVertical: Spacing.sm,
            borderRadius: Radius.md, borderWidth: 1, borderColor: Colors.primary, backgroundColor: Colors.white },
  accionTexto: { color: Colors.primary, fontWeight: '700', fontSize: Typography.sm },
  seccion: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary, marginTop: Spacing.lg, marginBottom: Spacing.sm },
  alerta: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, backgroundColor: Colors.white, borderRadius: Radius.md,
            padding: Spacing.sm, marginBottom: Spacing.xs, borderLeftWidth: 3 },
  card: { flexDirection: 'row', alignItems: 'center', backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.md, marginBottom: Spacing.xs, ...Shadow.sm },
  nombre: { fontSize: Typography.base, fontWeight: '600', color: Colors.textPrimary },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary },
  monto: { fontWeight: '700', color: Colors.textPrimary, marginLeft: Spacing.sm },
  vacio: { textAlign: 'center', color: Colors.textSecondary, marginTop: Spacing.md },
});
