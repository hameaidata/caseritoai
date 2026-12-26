import React, { useState, useEffect, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  ActivityIndicator, Alert,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import Toast from 'react-native-toast-message';

import { inventarioApi, comprasApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { Card } from '../../components/common/Card';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { Ayuda } from '../../components/common/Ayuda';

const TIPO_KARDEX_LABEL: Record<string, { label: string; color: string; icon: string; signo: string }> = {
  ENTRADA_COMPRA:    { label: 'Compra',      color: Colors.secondary,  icon: 'arrow-down-circle', signo: '+' },
  SALIDA_VENTA:      { label: 'Venta',        color: Colors.danger,     icon: 'arrow-up-circle',   signo: '-' },
  AJUSTE_POSITIVO:   { label: 'Ajuste +',     color: Colors.primary,    icon: 'add-circle',        signo: '+' },
  AJUSTE_NEGATIVO:   { label: 'Ajuste -',     color: Colors.warning,    icon: 'remove-circle',     signo: '-' },
  DEVOLUCION_VENTA:  { label: 'Dev. venta',   color: Colors.secondary,  icon: 'return-up-back',    signo: '+' },
  DEVOLUCION_COMPRA: { label: 'Dev. compra',  color: Colors.danger,     icon: 'return-down-forward', signo: '-' },
};

export default function ProductoDetalleScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { usuario } = useAuthStore();
  const esAdmin = usuario?.es_admin ?? false;

  const [producto, setProducto] = useState<any>(null);
  const [kardex, setKardex] = useState<any[]>([]);
  // [v2.2] Último costo con cada proveedor y filtro del kárdex por proveedor
  const [costos, setCostos] = useState<any[]>([]);
  const [filtroProveedor, setFiltroProveedor] = useState<string | null>(null);
  const [historial, setHistorial] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [ajusteVisible, setAjusteVisible] = useState(false);

  useEffect(() => { cargar(); }, [id]);

  // Recarga al volver a esta pantalla (ej. tras un ajuste de stock hecho
  // desde otro dispositivo, o una venta que descontó este producto).
  useFocusEffect(
    useCallback(() => {
      cargar();
    }, [id])
  );

  const cargar = async () => {
    try {
      const [pRes, kRes, cRes] = await Promise.all([
        inventarioApi.obtenerProducto(id),
        inventarioApi.kardexProducto(id, filtroProveedor || undefined),
        comprasApi.costosPorProveedor(id).catch(() => ({ data: [] })),
      ]);
      setProducto(pRes.data);
      setKardex(kRes.data);
      setCostos(cRes.data);
      inventarioApi.historialPrecios(id).then((r) => setHistorial(r.data)).catch(() => setHistorial([]));
    } catch {
      Toast.show({ type: 'error', text1: 'Error al cargar producto' });
    } finally {
      setLoading(false);
    }
  };

  const regularizarACero = () => {
    const stockActual = producto.stock_actual;
    Alert.alert(
      'Regularizar stock a 0',
      `El stock quedó en ${stockActual} (negativo) por ventas/fiados registrados sin actualizar tu inventario. ¿Poner el stock de "${producto.nombre}" en 0 para empezar a llevarlo al día?`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Poner en 0',
          onPress: async () => {
            try {
              await inventarioApi.ajustarStock(id, {
                cantidad: -stockActual,
                descripcion: 'Regularización a cero (stock quedó negativo)',
              });
              Toast.show({ type: 'success', text1: 'Stock regularizado a 0' });
              cargar();
            } catch (e: any) {
              Toast.show({ type: 'error', text1: e.response?.data?.detail || 'Error al regularizar' });
            }
          },
        },
      ]
    );
  };

  const confirmarEliminar = () => {
    Alert.alert(
      '⚠️ Desactivar producto',
      `¿Desactivar "${producto.nombre}"? Ya no aparecerá en el inventario ni en ventas.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Desactivar',
          style: 'destructive',
          onPress: async () => {
            try {
              await inventarioApi.eliminarProducto(id);
              Toast.show({ type: 'success', text1: 'Producto desactivado' });
              router.back();
            } catch {
              Toast.show({ type: 'error', text1: 'Error al desactivar' });
            }
          },
        },
      ]
    );
  };

  if (loading) return <ActivityIndicator style={{ flex: 1 }} color={Colors.secondary} size="large" />;
  if (!producto) return null;

  const stock = producto.stock_actual;
  const alertaStock = producto.alerta_stock;

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <ScrollView showsVerticalScrollIndicator={false}>

        {/* Header */}
        <View style={styles.header}>
          <TouchableOpacity onPress={() => router.back()} style={styles.back}>
            <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
          </TouchableOpacity>
          <View style={styles.headerCenter}>
            <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.headerTitle, { flexShrink: 1 }]} numberOfLines={2}>Producto</Text><Ayuda id="productoDetalle" /></View>
            <Text style={styles.headerSub}>Inventario · Kardex</Text>
          </View>
          {esAdmin && (
            <TouchableOpacity onPress={() => router.push({ pathname: '/inventario/nuevo', params: { id } })} style={styles.back}>
              <Ionicons name="create-outline" size={moderateScale(20)} color={Colors.secondary} />
            </TouchableOpacity>
          )}
        </View>

        {/* Info */}
        <Card style={styles.card}>
          <View style={styles.productoHeader}>
            <View style={[styles.avatar, { backgroundColor: alertaStock ? Colors.dangerLight : Colors.secondaryLight }]}>
              <Ionicons name="cube-outline" size={moderateScale(28)} color={alertaStock ? Colors.danger : Colors.secondary} />
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.nombre}>{producto.nombre}</Text>
              {producto.codigo ? <Text style={styles.codigo}>{producto.codigo}</Text> : null}
            </View>
          </View>

          {/* Stock */}
          <View style={[styles.stockBox, { backgroundColor: stock < 0 ? Colors.dangerLight : alertaStock ? Colors.dangerLight : Colors.secondaryLight }]}>
            <Text style={[styles.stockLabel, { color: stock < 0 || alertaStock ? Colors.danger : Colors.secondary }]}>
              {stock < 0 ? '⚠️ Stock negativo' : alertaStock ? '⚠️ Stock bajo' : 'Stock actual'}
            </Text>
            <Text style={[styles.stockNum, { color: stock < 0 || alertaStock ? Colors.danger : Colors.secondary }]}>
              {stock % 1 === 0 ? stock : stock.toFixed(2)} {producto.unidad_venta}
            </Text>
            {producto.stock_minimo > 0 && (
              <Text style={[styles.stockMin, { color: alertaStock ? Colors.danger : Colors.textSecondary }]}>
                Mínimo: {producto.stock_minimo} {producto.unidad_venta}
              </Text>
            )}
            {stock < 0 && (
              <Text style={styles.stockNegHint}>
                Se vendió/fio más de lo que tenías registrado. Puedes regularizarlo abajo.
              </Text>
            )}
          </View>

          {/* Precios */}
          <View style={styles.preciosRow}>
            <View style={styles.precioBox}>
              <Text style={styles.precioLabel}>Precio venta</Text>
              <Text style={styles.precioVal}>S/{parseFloat(producto.precio_venta).toFixed(2)}</Text>
            </View>
            <View style={styles.precioBox}>
              <Text style={styles.precioLabel}>Costo promedio</Text>
              <Text style={styles.precioVal}>S/{parseFloat(producto.costo_promedio).toFixed(2)}</Text>
            </View>
            <View style={styles.precioBox}>
              <Text style={styles.precioLabel}>Margen</Text>
              <Text style={[styles.precioVal, { color: Colors.secondary }]}>
                {producto.costo_promedio > 0
                  ? `${(((parseFloat(producto.precio_venta) - parseFloat(producto.costo_promedio)) / parseFloat(producto.precio_venta)) * 100).toFixed(0)}%`
                  : '—'}
              </Text>
            </View>
          </View>

          {/* Conversión unidades */}
          {producto.unidad_venta !== producto.unidad_compra && (
            <View style={styles.convRow}>
              <Ionicons name="swap-horizontal" size={moderateScale(14)} color={Colors.primary} />
              <Text style={styles.convText}>
                1 {producto.unidad_compra} = {producto.factor_conversion} {producto.unidad_venta}
              </Text>
            </View>
          )}

          {/* Vencimiento */}
          {producto.fecha_vencimiento && (
            <View style={[styles.vencRow, producto.alerta_vencimiento && { backgroundColor: Colors.warningLight }]}>
              <Ionicons name="time-outline" size={moderateScale(14)} color={producto.alerta_vencimiento ? Colors.warning : Colors.textSecondary} />
              <Text style={[styles.vencText, producto.alerta_vencimiento && { color: Colors.warning }]}>
                Vence: {producto.fecha_vencimiento}
              </Text>
            </View>
          )}
        </Card>

        {/* Acciones */}
        {esAdmin && (
          <View style={styles.acciones}>
            <TouchableOpacity
              style={[styles.accionBtn, { backgroundColor: Colors.secondary }]}
              onPress={() => router.push({ pathname: '/inventario/ajuste', params: { id, nombre: producto.nombre, stock: String(producto.stock_actual) } })}
            >
              <Ionicons name="layers-outline" size={moderateScale(20)} color={Colors.white} />
              <Text style={styles.accionText}>Ajustar stock</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={[styles.accionBtn, { backgroundColor: Colors.dangerLight, borderWidth: 1, borderColor: Colors.danger }]}
              onPress={confirmarEliminar}
            >
              <Ionicons name="trash-outline" size={moderateScale(20)} color={Colors.danger} />
              <Text style={[styles.accionText, { color: Colors.danger }]}>Desactivar</Text>
            </TouchableOpacity>
          </View>
        )}
        {esAdmin && stock < 0 && (
          <View style={styles.accionesFullRow}>
            <TouchableOpacity
              style={[styles.accionBtn, { backgroundColor: Colors.warning }]}
              onPress={regularizarACero}
            >
              <Ionicons name="refresh-circle-outline" size={moderateScale(20)} color={Colors.white} />
              <Text style={styles.accionText}>Regularizar stock a 0</Text>
            </TouchableOpacity>
          </View>
        )}

        {/* [v2.2] Producto de una compra sin precio: bloqueado para la venta */}
        {producto.precio_pendiente && (
          <TouchableOpacity style={[styles.section, { backgroundColor: Colors.warningLight, borderRadius: Radius.md, padding: Spacing.md }]}
            onPress={() => router.push('/precios-pendientes')}>
            <Text style={{ color: Colors.warning, fontWeight: '700' }}>🔒 Bloqueado para la venta</Text>
            <Text style={{ color: Colors.textPrimary, fontSize: Typography.sm }}>Llegó en una compra y aún no tiene precio de venta. Tócalo para ponérselo.</Text>
          </TouchableOpacity>
        )}

        {historial.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Historial de precios</Text>
            {historial.slice(0, 10).map((h, i) => (
              <View key={i} style={styles.movItem}>
                <View style={styles.movInfo}>
                  <Text style={styles.movLabel}>S/{h.precio_anterior.toFixed(2)} → S/{h.precio_nuevo.toFixed(2)}</Text>
                  <Text style={styles.movFecha}>
                    {format(new Date(h.fecha), "d MMM yyyy · HH:mm", { locale: es })} · {h.usuario || '—'} · {h.origen === 'COMPRA' ? `compra ${h.comprobante || ''}` : h.origen === 'EXCEL' ? 'Excel' : 'manual'}
                  </Text>
                </View>
              </View>
            ))}
          </View>
        )}

        {/* [v2.2] Proveedores de este producto */}
        {costos.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Proveedores — último costo</Text>
            {costos.map((c) => (
              <TouchableOpacity key={c.proveedor_id} style={styles.movItem}
                onPress={() => { const n = filtroProveedor === c.proveedor_id ? null : c.proveedor_id; setFiltroProveedor(n);
                  inventarioApi.kardexProducto(id, n || undefined).then((r) => setKardex(r.data)).catch(() => {}); }}>
                <View style={styles.movInfo}>
                  <Text style={styles.movLabel}>{c.proveedor_nombre}{c.mas_barato ? '  · más barato' : ''}</Text>
                  <Text style={styles.movFecha}>{c.codigo_proveedor ? `Cód. ${c.codigo_proveedor} · ` : ''}{c.ultima_compra ? `última compra ${c.ultima_compra.split('-').reverse().join('/')}` : ''}</Text>
                </View>
                <View style={styles.movRight}>
                  <Text style={[styles.movCant, { color: c.mas_barato ? Colors.secondary : Colors.textPrimary }]}>
                    {c.ultimo_costo !== null ? Number(c.ultimo_costo).toFixed(2) : '—'}
                  </Text>
                  <Text style={styles.movSaldo}>{filtroProveedor === c.proveedor_id ? 'filtrando kárdex' : 'ver en kárdex'}</Text>
                </View>
              </TouchableOpacity>
            ))}
          </View>
        )}

        {/* Kardex */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>Kardex — Movimientos de stock{filtroProveedor ? ' (filtrado por proveedor)' : ''}</Text>
          {kardex.length === 0 ? (
            <View style={styles.empty}><Text style={styles.emptyText}>Sin movimientos de stock aún</Text></View>
          ) : (
            kardex.map((mov) => {
              const info = TIPO_KARDEX_LABEL[mov.tipo] || { label: mov.tipo, color: Colors.gray400, icon: 'ellipse', signo: '+' };
              return (
                <View key={mov.id} style={styles.movItem}>
                  <View style={[styles.movIcon, { backgroundColor: info.color + '22' }]}>
                    <Ionicons name={info.icon as any} size={moderateScale(18)} color={info.color} />
                  </View>
                  <View style={styles.movInfo}>
                    <Text style={styles.movLabel}>{info.label}</Text>
                    <Text style={styles.movDesc} numberOfLines={1}>
                      {mov.proveedor_nombre ? `${mov.proveedor_nombre}${mov.comprobante ? ' · ' + mov.comprobante : ''}` : (mov.descripcion || '—')}
                    </Text>
                    <Text style={styles.movFecha}>{format(new Date(mov.created_at), "d MMM · HH:mm", { locale: es })}</Text>
                  </View>
                  <View style={styles.movRight}>
                    <Text style={[styles.movCant, { color: info.color }]}>
                      {info.signo}{mov.cantidad % 1 === 0 ? mov.cantidad : mov.cantidad.toFixed(2)}
                    </Text>
                    <Text style={styles.movSaldo}>→ {mov.saldo_resultante % 1 === 0 ? mov.saldo_resultante : mov.saldo_resultante.toFixed(2)}</Text>
                  </View>
                </View>
              );
            })
          )}
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  back: { padding: Spacing.xs },
  headerCenter: { flex: 1, alignItems: 'center' },
  headerTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  headerSub: { fontSize: Typography.xs, color: Colors.secondary, fontWeight: Typography.medium },
  card: { margin: Spacing.base, marginBottom: 0 },
  productoHeader: { flexDirection: 'row', alignItems: 'center', gap: Spacing.md, marginBottom: Spacing.md },
  avatar: { width: moderateScale(52), height: moderateScale(52), borderRadius: Radius.lg, alignItems: 'center', justifyContent: 'center' },
  nombre: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary },
  codigo: { fontSize: Typography.xs, color: Colors.gray400 },
  stockBox: { borderRadius: Radius.lg, padding: Spacing.md, alignItems: 'center', marginBottom: Spacing.md },
  stockLabel: { fontSize: Typography.sm, fontWeight: Typography.medium },
  stockNum: { fontSize: Typography['3xl'], fontWeight: Typography.extrabold },
  stockMin: { fontSize: Typography.xs },
  stockNegHint: { fontSize: Typography.xs, color: Colors.danger, textAlign: 'center', marginTop: Spacing.xs },
  preciosRow: { flexDirection: 'row', gap: Spacing.sm, marginBottom: Spacing.sm },
  precioBox: { flex: 1, alignItems: 'center', backgroundColor: Colors.background, borderRadius: Radius.md, padding: Spacing.sm },
  precioLabel: { fontSize: Typography.xs, color: Colors.textSecondary },
  precioVal: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary },
  convRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, backgroundColor: Colors.primaryLight, borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.sm },
  convText: { fontSize: Typography.xs, color: Colors.primary, fontWeight: Typography.medium },
  vencRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, backgroundColor: Colors.background, borderRadius: Radius.md, padding: Spacing.sm },
  vencText: { fontSize: Typography.xs, color: Colors.textSecondary },
  acciones: { flexDirection: 'row', gap: Spacing.sm, margin: Spacing.base },
  accionesFullRow: { marginHorizontal: Spacing.base, marginBottom: Spacing.base },
  accionBtn: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.sm, paddingVertical: Spacing.md, borderRadius: Radius.lg },
  accionText: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.white },
  section: { marginHorizontal: Spacing.base, marginTop: Spacing.base, marginBottom: Spacing.xl },
  sectionTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary, marginBottom: Spacing.md },
  movItem: { flexDirection: 'row', alignItems: 'center', backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, marginBottom: Spacing.sm, borderWidth: 1, borderColor: Colors.border, ...Shadow.sm },
  movIcon: { width: moderateScale(36), height: moderateScale(36), borderRadius: Radius.full, alignItems: 'center', justifyContent: 'center', marginRight: Spacing.md },
  movInfo: { flex: 1 },
  movLabel: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textPrimary },
  movDesc: { fontSize: Typography.xs, color: Colors.textSecondary },
  movFecha: { fontSize: Typography.xs, color: Colors.gray400 },
  movRight: { alignItems: 'flex-end' },
  movCant: { fontSize: Typography.base, fontWeight: Typography.bold },
  movSaldo: { fontSize: Typography.xs, color: Colors.textSecondary },
  empty: { alignItems: 'center', paddingVertical: Spacing.xl },
  emptyText: { fontSize: Typography.sm, color: Colors.textSecondary },
});
