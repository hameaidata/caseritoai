import React, { useState, useEffect, useCallback, memo } from 'react';
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  TextInput, RefreshControl, ActivityIndicator, Alert,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';
import * as FileSystem from 'expo-file-system/legacy'; // [v2] SDK 54: la API clásica pasó a /legacy
import * as Sharing from 'expo-sharing';
import * as DocumentPicker from 'expo-document-picker';

import { inventarioApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { useRealtimeStore } from '../../store/realtimeStore';
import { errorLogger } from '../../services/errorLogger';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';

interface Producto {
  id: string;
  nombre: string;
  codigo: string | null;
  unidad_venta: string;
  precio_venta: number;
  stock_actual: number;
  stock_minimo: number;
  costo_promedio: number;
  alerta_stock: boolean;
  alerta_vencimiento: boolean;
  activo: boolean;
  precio_pendiente?: boolean;  // [v2.2] bloqueado para la venta hasta tener precio
}

const UNIDAD_LABEL: Record<string, string> = {
  UND: 'und', KG: 'kg', G: 'g', LT: 'lt', ML: 'ml',
  CJA: 'cja', BOL: 'bol', DOC: 'doc', PAQ: 'paq', M: 'm', SRV: 'srv',
};

const ProductoItem = memo(({ item, onPress }: { item: Producto; onPress: (id: string) => void }) => (
  <TouchableOpacity style={styles.card} onPress={() => onPress(item.id)} activeOpacity={0.7}>
    <View style={[styles.stockBadge, {
      backgroundColor: item.alerta_stock ? Colors.dangerLight : (item.stock_actual > 0 ? Colors.secondaryLight : Colors.gray100),
    }]}>
      <Text style={[styles.stockNum, {
        color: item.alerta_stock ? Colors.danger : (item.stock_actual > 0 ? Colors.secondary : Colors.gray400),
      }]}>
        {item.stock_actual % 1 === 0 ? item.stock_actual : item.stock_actual.toFixed(2)}
      </Text>
      <Text style={[styles.stockUnit, { color: item.alerta_stock ? Colors.danger : Colors.textSecondary }]}>
        {UNIDAD_LABEL[item.unidad_venta] || item.unidad_venta}
      </Text>
    </View>
    <View style={styles.info}>
      <View style={styles.row}>
        <Text style={styles.nombre} numberOfLines={1}>{item.nombre}</Text>
        {item.alerta_stock && (
          <Ionicons name="warning" size={moderateScale(14)} color={Colors.danger} />
        )}
        {item.alerta_vencimiento && (
          <Ionicons name="time" size={moderateScale(14)} color={Colors.warning} />
        )}
      </View>
      {item.codigo ? <Text style={styles.codigo}>{item.codigo}</Text> : null}
    </View>
    {item.precio_pendiente
      ? <Text style={[styles.precio, { color: Colors.warning, fontSize: Typography.xs }]}>🔒 Sin precio</Text>
      : <Text style={styles.precio}>S/{parseFloat(String(item.precio_venta)).toFixed(2)}</Text>}
  </TouchableOpacity>
));

export default function InventarioScreen() {
  const router = useRouter();
  const { usuario } = useAuthStore();
  const esAdmin = usuario?.es_admin ?? false;

  const [productos, setProductos] = useState<Producto[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [search, setSearch] = useState('');
  const [soloAlertas, setSoloAlertas] = useState(false);
  const [alertaCount, setAlertaCount] = useState(0);
  const [sinPrecio, setSinPrecio] = useState(0);
  const [procesandoExcel, setProcesandoExcel] = useState(false);

  const cargar = useCallback(async (q?: string, alertas?: boolean) => {
    try {
      const res = await inventarioApi.listarProductos(q, undefined, alertas);
      setProductos(res.data);
      if (!alertas) {
        // contar alertas para el badge
        const total = res.data.filter((p: Producto) => p.alerta_stock || p.alerta_vencimiento).length;
        setAlertaCount(total);
        setSinPrecio(res.data.filter((p: Producto) => p.precio_pendiente).length);
      }
    } catch {
      Toast.show({ type: 'error', text1: 'Error al cargar inventario' });
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { cargar(); }, []);

  useEffect(() => {
    const t = setTimeout(() => cargar(search, soloAlertas), 400);
    return () => clearTimeout(t);
  }, [search, soloAlertas]);

  // Recarga al volver a esta pantalla (ej. tras registrar una venta o un
  // ajuste de stock en otra pestaña) — sin esto había que refrescar a mano.
  useFocusEffect(
    useCallback(() => {
      cargar(search, soloAlertas);
    }, [search, soloAlertas])
  );

  const irAProducto = useCallback((id: string) => {
    router.push({ pathname: '/inventario/[id]', params: { id } });
  }, [router]);

  // Tiempo real: si otro dispositivo importa productos por Excel, esta
  // lista se refresca sola.
  const ultimoEvento = useRealtimeStore((s) => s.ultimoEvento);
  useEffect(() => {
    if (!ultimoEvento) return;
    if (ultimoEvento.tipo === 'productos_importados') {
      cargar(search, soloAlertas);
    }
  }, [ultimoEvento]);

  const descargarPlantilla = async () => {
    Toast.show({ type: 'info', text1: 'Generando plantilla...' });
    try {
      const res = await inventarioApi.descargarPlantillaExcel();
      const reader = new FileReader();
      reader.readAsDataURL(res.data);
      reader.onloadend = async () => {
        const base64 = (reader.result as string).split(',')[1];
        const path = `${FileSystem.cacheDirectory}plantilla_productos_caseritoai.xlsx`;
        await FileSystem.writeAsStringAsync(path, base64, { encoding: FileSystem.EncodingType.Base64 });
        const puedeCompartir = await Sharing.isAvailableAsync();
        if (puedeCompartir) {
          await Sharing.shareAsync(path, {
            mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
          });
        } else {
          Toast.show({ type: 'error', text1: 'Compartir no disponible en este dispositivo' });
        }
      };
    } catch (e) {
      errorLogger.log(e, 'Inventario/descargarPlantilla');
      Toast.show({ type: 'error', text1: 'Error al generar la plantilla' });
    }
  };

  const cargarExcel = async () => {
    try {
      const resultado = await DocumentPicker.getDocumentAsync({
        // MIME real de .xlsx — algunos gestores de archivos de Android
        // igual permiten elegir cualquier archivo, por eso también se
        // valida la extensión del lado del backend.
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        copyToCacheDirectory: true,
      });
      if (resultado.canceled || !resultado.assets?.[0]) return;

      const archivo = resultado.assets[0];
      setProcesandoExcel(true);
      Toast.show({ type: 'info', text1: 'Subiendo e importando productos...' });

      const res = await inventarioApi.importarProductosExcel({
        uri: archivo.uri,
        name: archivo.name || 'productos.xlsx',
        mimeType: archivo.mimeType,
      });

      const { creados, errores } = res.data as { creados: number; errores: string[] };
      if (creados > 0) {
        Toast.show({
          type: errores.length > 0 ? 'info' : 'success',
          text1: `${creados} producto${creados === 1 ? '' : 's'} importado${creados === 1 ? '' : 's'}`,
          text2: errores.length > 0 ? `${errores.length} fila(s) con error` : undefined,
        });
      }
      if (errores.length > 0) {
        Alert.alert(
          'Filas con error',
          errores.slice(0, 15).join('\n') + (errores.length > 15 ? `\n... y ${errores.length - 15} más` : ''),
        );
      }
      if (creados === 0 && errores.length === 0) {
        Toast.show({ type: 'info', text1: 'El archivo no tenía filas para importar' });
      }
      cargar(search, soloAlertas);
    } catch (e: any) {
      errorLogger.log(e, 'Inventario/cargarExcel');
      Toast.show({
        type: 'error',
        text1: 'Error al importar el Excel',
        text2: e.response?.data?.detail || 'Revisa que sea un archivo .xlsx válido',
      });
    } finally {
      setProcesandoExcel(false);
    }
  };

  const renderItem = useCallback(({ item }: { item: Producto }) => (
    <ProductoItem item={item} onPress={irAProducto} />
  ), [irAProducto]);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <View>
          <Text style={styles.title}>Inventario</Text>
          <Text style={styles.subtitle}>Stock · Productos · Kardex</Text>
        </View>
        {esAdmin && (
          <View style={styles.headerBtns}>
            <TouchableOpacity
              style={styles.excelBtn}
              onPress={descargarPlantilla}
              disabled={procesandoExcel}
            >
              <Ionicons name="download-outline" size={moderateScale(20)} color={Colors.secondary} />
            </TouchableOpacity>
            <TouchableOpacity
              style={styles.excelBtn}
              onPress={cargarExcel}
              disabled={procesandoExcel}
            >
              {procesandoExcel ? (
                <ActivityIndicator size="small" color={Colors.secondary} />
              ) : (
                <Ionicons name="cloud-upload-outline" size={moderateScale(20)} color={Colors.secondary} />
              )}
            </TouchableOpacity>
            <TouchableOpacity style={styles.addBtn} onPress={() => router.push('/inventario/nuevo')}>
              <Ionicons name="add" size={moderateScale(22)} color={Colors.white} />
            </TouchableOpacity>
          </View>
        )}
      </View>

      {/* [v2.2] Productos de compras que aún no tienen precio de venta */}
      {esAdmin && sinPrecio > 0 && (
        <TouchableOpacity style={[styles.alertaBanner, { backgroundColor: Colors.warningLight }]} onPress={() => router.push('/precios-pendientes')}>
          <Ionicons name="lock-closed" size={moderateScale(16)} color={Colors.warning} />
          <Text style={[styles.alertaBannerText, { color: Colors.warning }]}>{sinPrecio} producto{sinPrecio > 1 ? 's' : ''} bloqueado{sinPrecio > 1 ? 's' : ''} hasta que les pongas precio</Text>
          <Ionicons name="chevron-forward" size={moderateScale(14)} color={Colors.warning} />
        </TouchableOpacity>
      )}

      {/* Alertas banner */}
      {alertaCount > 0 && !soloAlertas && (
        <TouchableOpacity style={styles.alertaBanner} onPress={() => setSoloAlertas(true)}>
          <Ionicons name="warning" size={moderateScale(16)} color={Colors.danger} />
          <Text style={styles.alertaBannerText}>{alertaCount} producto{alertaCount > 1 ? 's' : ''} con alerta de stock o vencimiento</Text>
          <Ionicons name="chevron-forward" size={moderateScale(14)} color={Colors.danger} />
        </TouchableOpacity>
      )}

      <View style={styles.searchRow}>
        <View style={styles.searchBox}>
          <Ionicons name="search" size={moderateScale(18)} color={Colors.gray400} />
          <TextInput
            style={styles.searchInput}
            placeholder="Buscar producto..."
            placeholderTextColor={Colors.gray400}
            value={search}
            onChangeText={setSearch}
          />
          {search.length > 0 && (
            <TouchableOpacity onPress={() => setSearch('')}>
              <Ionicons name="close-circle" size={moderateScale(18)} color={Colors.gray400} />
            </TouchableOpacity>
          )}
        </View>
        <TouchableOpacity
          style={[styles.filtroBtn, soloAlertas && styles.filtroBtnActive]}
          onPress={() => setSoloAlertas(!soloAlertas)}
        >
          <Ionicons name="warning" size={moderateScale(18)} color={soloAlertas ? Colors.white : Colors.danger} />
        </TouchableOpacity>
      </View>

      {loading ? (
        <ActivityIndicator style={{ flex: 1 }} color={Colors.secondary} size="large" />
      ) : (
        <FlatList
          data={productos}
          keyExtractor={(item) => item.id}
          renderItem={renderItem}
          contentContainerStyle={styles.list}
          showsVerticalScrollIndicator={false}
          removeClippedSubviews
          maxToRenderPerBatch={10}
          initialNumToRender={12}
          windowSize={5}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={() => { setRefreshing(true); cargar(search, soloAlertas); }}
              colors={[Colors.secondary]}
              tintColor={Colors.secondary}
            />
          }
          ListEmptyComponent={
            <View style={styles.empty}>
              <Text style={styles.emptyEmoji}>📦</Text>
              <Text style={styles.emptyTitle}>
                {soloAlertas ? 'Sin alertas activas' : 'Sin productos aún'}
              </Text>
              <Text style={styles.emptyHint}>
                {soloAlertas ? 'Tu stock está en orden' : esAdmin ? 'Toca + para agregar tu primer producto' : 'El administrador puede agregar productos'}
              </Text>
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
  subtitle: { fontSize: Typography.xs, color: Colors.secondary, fontWeight: Typography.medium },
  addBtn: { width: moderateScale(40), height: moderateScale(40), borderRadius: Radius.full, backgroundColor: Colors.secondary, alignItems: 'center', justifyContent: 'center' },
  headerBtns: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  excelBtn: { width: moderateScale(40), height: moderateScale(40), borderRadius: Radius.full, backgroundColor: Colors.white, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: Colors.border },
  alertaBanner: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginHorizontal: Spacing.base, marginBottom: Spacing.sm, backgroundColor: Colors.dangerLight, borderRadius: Radius.md, paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  alertaBannerText: { flex: 1, fontSize: Typography.xs, color: Colors.danger, fontWeight: Typography.medium },
  searchRow: { flexDirection: 'row', gap: Spacing.sm, paddingHorizontal: Spacing.base, marginBottom: Spacing.md },
  searchBox: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, backgroundColor: Colors.white, borderRadius: Radius.lg, paddingHorizontal: Spacing.md, borderWidth: 1, borderColor: Colors.border, height: moderateScale(46) },
  searchInput: { flex: 1, fontSize: Typography.base, color: Colors.textPrimary },
  filtroBtn: { width: moderateScale(46), height: moderateScale(46), borderRadius: Radius.lg, backgroundColor: Colors.white, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: Colors.border },
  filtroBtnActive: { backgroundColor: Colors.danger, borderColor: Colors.danger },
  list: { paddingHorizontal: Spacing.base, paddingBottom: Spacing.xl },
  card: { flexDirection: 'row', alignItems: 'center', backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, marginBottom: Spacing.sm, borderWidth: 1, borderColor: Colors.border, ...Shadow.sm, gap: Spacing.md },
  stockBadge: { width: moderateScale(56), alignItems: 'center', borderRadius: Radius.md, paddingVertical: Spacing.xs },
  stockNum: { fontSize: Typography.base, fontWeight: Typography.bold },
  stockUnit: { fontSize: Typography.xs },
  info: { flex: 1 },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs },
  nombre: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.textPrimary, flex: 1 },
  codigo: { fontSize: Typography.xs, color: Colors.gray400, marginTop: 2 },
  precio: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary },
  empty: { alignItems: 'center', paddingTop: Spacing['4xl'] },
  emptyEmoji: { fontSize: moderateScale(48), marginBottom: Spacing.base },
  emptyTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  emptyHint: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center', marginTop: Spacing.sm },
});
