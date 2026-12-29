import React, { useState, useEffect, useCallback, memo } from 'react';
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  TextInput, RefreshControl, ActivityIndicator, Alert, Modal, ScrollView,
} from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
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
import { Ayuda } from '../../components/common/Ayuda';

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
  const insets = useSafeAreaInsets();   // [v2.3] hojas de abajo sobre los botones del celular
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
  // [v2.2] Revisión antes de importar: códigos que ya existen y qué nombre conservar
  type Existente = { codigo: string; producto_id: string; nombre_actual: string; nombre_excel: string;
                     conflicto_nombre: boolean; stock_actual: number; stock_a_sumar: number; stock_final: number };
  const [revision, setRevision] = useState<{
    archivo: { uri: string; name: string; mimeType?: string }; nuevos: number; existentes: Existente[]; errores: string[];
  } | null>(null);
  const [nombresElegidos, setNombresElegidos] = useState<Record<string, 'actual' | 'nuevo'>>({});
  // [v2.2] Productos duplicados ya ingresados: fusionarlos sumando el stock
  type ProdDup = { id: string; nombre: string; codigo: string | null; stock_actual: number; precio_venta: number };
  type GrupoDup = { motivo: string; codigo: string | null; stock_total: number; productos: ProdDup[] };
  const [duplicados, setDuplicados] = useState<GrupoDup[]>([]);
  const [verDuplicados, setVerDuplicados] = useState(false);
  const [conservar, setConservar] = useState<Record<number, string>>({});   // grupo → producto que queda
  const [nombreFinal, setNombreFinal] = useState<Record<number, string>>({}); // grupo → nombre que queda
  const [fusionando, setFusionando] = useState<number | null>(null);

  const cargarDuplicados = useCallback(async () => {
    if (!esAdmin) return;
    try {
      const r = await inventarioApi.duplicados();
      const grupos: GrupoDup[] = r.data || [];
      setDuplicados(grupos);
      setConservar(Object.fromEntries(grupos.map((g, i) => [i, g.productos[0].id])));
      setNombreFinal(Object.fromEntries(grupos.map((g, i) => [i, g.productos[0].nombre])));
    } catch { /* sin bloqueo: es solo una ayuda */ }
  }, [esAdmin]);

  const fusionarGrupo = async (i: number) => {
    const g = duplicados[i];
    const queda = conservar[i] || g.productos[0].id;
    setFusionando(i);
    try {
      await inventarioApi.fusionarDuplicados({
        conservar_id: queda,
        fusionar_ids: g.productos.filter(p => p.id !== queda).map(p => p.id),
        nombre: nombreFinal[i],
      });
      Toast.show({ type: 'success', text1: 'Productos fusionados',
                   text2: `${nombreFinal[i]} · stock ${g.stock_total}` });
      const restantes = duplicados.filter((_, k) => k !== i);
      if (restantes.length === 0) setVerDuplicados(false);
      await cargarDuplicados();
      cargar(search, soloAlertas);
    } catch (e: any) {
      Toast.show({ type: 'error', text1: e.response?.data?.detail || 'No se pudo fusionar' });
    } finally {
      setFusionando(null);
    }
  };

  const cargar = useCallback(async (q?: string, alertas?: boolean) => {
    try {
      const res = await inventarioApi.listarProductos(q, undefined, alertas);
      setProductos(res.data);
      if (!alertas) {
        // contar alertas para el badge
        const total = res.data.filter((p: Producto) => p.alerta_stock || p.alerta_vencimiento).length;
        setAlertaCount(total);
        setSinPrecio(res.data.filter((p: Producto) => p.precio_pendiente).length);
        cargarDuplicados();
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

  const mostrarResultado = (creados: number, actualizados: number, errores: string[]) => {
    if (creados > 0 || actualizados > 0) {
      const partes = [];
      if (creados > 0) partes.push(`${creados} nuevo${creados === 1 ? '' : 's'}`);
      if (actualizados > 0) partes.push(`${actualizados} con stock sumado`);
      Toast.show({
        type: errores.length > 0 ? 'info' : 'success',
        text1: `Productos importados: ${partes.join(', ')}`,
        text2: errores.length > 0 ? `${errores.length} fila(s) con error` : undefined,
      });
    }
    if (errores.length > 0) {
      Alert.alert(
        'Filas con error',
        errores.slice(0, 15).join('\n') + (errores.length > 15 ? `\n... y ${errores.length - 15} más` : ''),
      );
    }
    if (creados === 0 && actualizados === 0 && errores.length === 0) {
      Toast.show({ type: 'info', text1: 'El archivo no tenía filas para importar' });
    }
  };

  const aplicarImportacion = async (archivo: { uri: string; name: string; mimeType?: string },
                                    decisiones: Record<string, 'actual' | 'nuevo'>) => {
    setProcesandoExcel(true);
    try {
      const res = await inventarioApi.importarProductosExcel(archivo, { decisiones });
      const { creados, actualizados = 0, errores } = res.data as { creados: number; actualizados?: number; errores: string[] };
      setRevision(null);
      mostrarResultado(creados, actualizados, errores);
      cargar(search, soloAlertas);
    } catch (e: any) {
      errorLogger.log(e, 'Inventario/aplicarImportacion');
      Toast.show({ type: 'error', text1: 'Error al importar el Excel', text2: e.response?.data?.detail });
    } finally {
      setProcesandoExcel(false);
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

      const asset = resultado.assets[0];
      const archivo = { uri: asset.uri, name: asset.name || 'productos.xlsx', mimeType: asset.mimeType };
      setProcesandoExcel(true);
      Toast.show({ type: 'info', text1: 'Revisando el Excel...' });

      // [v2.2] Primero se revisa: un código que ya existe suma stock al mismo producto
      const previa = await inventarioApi.importarProductosExcel(archivo, { vistaPrevia: true });
      const { nuevos = 0, existentes = [], errores = [] } = previa.data as {
        nuevos: number; existentes: Existente[]; errores: string[] };
      setProcesandoExcel(false);

      if (existentes.length === 0) {
        if (nuevos === 0) { mostrarResultado(0, 0, errores); return; }
        await aplicarImportacion(archivo, {});
        return;
      }
      setNombresElegidos(Object.fromEntries(existentes.map(e => [e.codigo, 'actual' as const])));
      setRevision({ archivo, nuevos, existentes, errores });
    } catch (e: any) {
      errorLogger.log(e, 'Inventario/cargarExcel');
      Toast.show({
        type: 'error',
        text1: 'Error al importar el Excel',
        text2: e.response?.data?.detail || 'Revisa que sea un archivo .xlsx válido',
      });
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
          <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.title, { flexShrink: 1 }]} numberOfLines={2}>Inventario</Text><Ayuda id="inventario" /></View>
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

      {/* [v2.2] Productos duplicados */}
      {esAdmin && duplicados.length > 0 && (
        <TouchableOpacity style={[styles.alertaBanner, { backgroundColor: Colors.primaryLight }]} onPress={() => setVerDuplicados(true)}>
          <Ionicons name="copy-outline" size={moderateScale(16)} color={Colors.primary} />
          <Text style={[styles.alertaBannerText, { color: Colors.primary }]}>
            {duplicados.length} producto{duplicados.length > 1 ? 's' : ''} duplicado{duplicados.length > 1 ? 's' : ''}: fusiónalos y suma su stock
          </Text>
          <Ionicons name="chevron-forward" size={moderateScale(14)} color={Colors.primary} />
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
      {/* [v2.2] Fusionar duplicados ya ingresados */}
      <Modal visible={verDuplicados} transparent animationType="slide" onRequestClose={() => setVerDuplicados(false)}>
        <View style={styles.revFondo}>
          <View style={[styles.revHoja, { paddingBottom: Spacing.xl + insets.bottom }]}>
            <Text style={styles.revTitulo}>Productos duplicados</Text>
            <Text style={styles.revAyuda}>
              Al fusionar queda un solo producto con la suma del stock, y su historial (ventas, fiados, compras, kárdex) pasa a él.
            </Text>
            <ScrollView style={{ maxHeight: moderateScale(420) }}>
              {duplicados.map((g, i) => (
                <View key={i} style={styles.revItem}>
                  <Text style={styles.revCodigo}>
                    {g.motivo === 'mismo código' ? `Código ${g.codigo}` : 'Mismo nombre'} · {g.productos.length} productos · stock total {g.stock_total}
                  </Text>
                  <Text style={styles.revPregunta}>¿Qué nombre conservar?</Text>
                  {g.productos.map(p => {
                    const elegido = nombreFinal[i] === p.nombre && conservar[i] === p.id;
                    return (
                      <TouchableOpacity key={p.id} style={[styles.revOpcion, elegido && styles.revOpcionActiva]}
                        onPress={() => { setConservar(x => ({ ...x, [i]: p.id })); setNombreFinal(x => ({ ...x, [i]: p.nombre })); }}>
                        <Ionicons name={elegido ? 'radio-button-on' : 'radio-button-off'} size={moderateScale(18)}
                          color={elegido ? Colors.primary : Colors.gray400} />
                        <View style={{ flex: 1 }}>
                          <Text style={styles.revNombre}>{p.nombre}</Text>
                          <Text style={styles.revOrigen}>
                            {p.codigo ? `Código ${p.codigo} · ` : ''}stock {p.stock_actual} · S/{Number(p.precio_venta).toFixed(2)}
                          </Text>
                        </View>
                      </TouchableOpacity>
                    );
                  })}
                  <TouchableOpacity style={[styles.revConfirmar, { marginTop: 6 }]} disabled={fusionando !== null}
                    onPress={() => Alert.alert('Fusionar productos',
                      `Quedará «${nombreFinal[i]}» con stock ${g.stock_total}. Los otros ${g.productos.length - 1} se desactivan y su historial pasa a este producto. Esto no se puede deshacer.`,
                      [{ text: 'Cancelar', style: 'cancel' }, { text: 'Fusionar', onPress: () => fusionarGrupo(i) }])}>
                    {fusionando === i ? <ActivityIndicator color={Colors.white} />
                      : <Text style={styles.revConfirmarTexto}>Fusionar y sumar stock</Text>}
                  </TouchableOpacity>
                </View>
              ))}
            </ScrollView>
            <TouchableOpacity style={styles.revCancelar} onPress={() => setVerDuplicados(false)}>
              <Text style={styles.revCancelarTexto}>Cerrar</Text>
            </TouchableOpacity>
          </View>
        </View>
      </Modal>

      {/* [v2.2] Códigos que ya existen: se suma el stock; el administrador elige el nombre */}
      <Modal visible={!!revision} transparent animationType="slide" onRequestClose={() => setRevision(null)}>
        <View style={styles.revFondo}>
          <View style={[styles.revHoja, { paddingBottom: Spacing.xl + insets.bottom }]}>
            <Text style={styles.revTitulo}>Productos que ya existen</Text>
            <Text style={styles.revAyuda}>
              {revision?.existentes.length} código{revision?.existentes.length === 1 ? '' : 's'} del Excel ya
              existe{revision?.existentes.length === 1 ? '' : 'n'}: su stock se suma al mismo producto.
              {revision && revision.nuevos > 0 ? ` Además se crearán ${revision.nuevos} productos nuevos.` : ''}
            </Text>
            <ScrollView style={{ maxHeight: moderateScale(380) }}>
              {revision?.existentes.map(e => (
                <View key={e.codigo} style={styles.revItem}>
                  <Text style={styles.revCodigo}>Código {e.codigo} · stock {e.stock_actual} + {e.stock_a_sumar} = {e.stock_final}</Text>
                  {e.conflicto_nombre ? (
                    <>
                      <Text style={styles.revPregunta}>¿Qué nombre conservar?</Text>
                      {(['actual', 'nuevo'] as const).map(op => {
                        const elegido = nombresElegidos[e.codigo] === op;
                        return (
                          <TouchableOpacity key={op} style={[styles.revOpcion, elegido && styles.revOpcionActiva]}
                            onPress={() => setNombresElegidos(x => ({ ...x, [e.codigo]: op }))}>
                            <Ionicons name={elegido ? 'radio-button-on' : 'radio-button-off'} size={moderateScale(18)}
                              color={elegido ? Colors.primary : Colors.gray400} />
                            <View style={{ flex: 1 }}>
                              <Text style={styles.revNombre}>{op === 'actual' ? e.nombre_actual : e.nombre_excel}</Text>
                              <Text style={styles.revOrigen}>{op === 'actual' ? 'Nombre actual en el inventario' : 'Nombre del Excel'}</Text>
                            </View>
                          </TouchableOpacity>
                        );
                      })}
                    </>
                  ) : (
                    <Text style={styles.revNombre}>{e.nombre_actual}</Text>
                  )}
                </View>
              ))}
            </ScrollView>
            <View style={styles.revBotones}>
              <TouchableOpacity style={styles.revCancelar} onPress={() => setRevision(null)} disabled={procesandoExcel}>
                <Text style={styles.revCancelarTexto}>Cancelar</Text>
              </TouchableOpacity>
              <TouchableOpacity style={styles.revConfirmar} disabled={procesandoExcel}
                onPress={() => revision && aplicarImportacion(revision.archivo, nombresElegidos)}>
                {procesandoExcel ? <ActivityIndicator color={Colors.white} />
                  : <Text style={styles.revConfirmarTexto}>Confirmar e importar</Text>}
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  revFondo: { flex: 1, backgroundColor: 'rgba(0,0,0,0.45)', justifyContent: 'flex-end' },
  revHoja: { backgroundColor: Colors.white, borderTopLeftRadius: Radius.lg, borderTopRightRadius: Radius.lg,
             padding: Spacing.lg, paddingBottom: Spacing.xl, gap: Spacing.sm, maxHeight: '88%' },
  revTitulo: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  revAyuda: { fontSize: Typography.sm, color: Colors.textSecondary },
  revItem: { paddingVertical: Spacing.sm, borderBottomWidth: 1, borderBottomColor: Colors.gray200, gap: 6 },
  revCodigo: { fontSize: Typography.xs, color: Colors.textSecondary, fontWeight: Typography.medium },
  revPregunta: { fontSize: Typography.sm, color: Colors.textPrimary, fontWeight: Typography.medium },
  revOpcion: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, padding: Spacing.sm,
               borderRadius: Radius.md, borderWidth: 1, borderColor: Colors.gray200 },
  revOpcionActiva: { borderColor: Colors.primary, backgroundColor: Colors.primaryLight },
  revNombre: { fontSize: Typography.sm, color: Colors.textPrimary },
  revOrigen: { fontSize: Typography.xs, color: Colors.textSecondary },
  revBotones: { flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.sm },
  revCancelar: { flex: 1, padding: Spacing.md, borderRadius: Radius.md, borderWidth: 1, borderColor: Colors.gray300, alignItems: 'center' },
  revCancelarTexto: { color: Colors.textPrimary, fontWeight: Typography.medium },
  revConfirmar: { flex: 2, padding: Spacing.md, borderRadius: Radius.md, backgroundColor: Colors.primary, alignItems: 'center' },
  revConfirmarTexto: { color: Colors.white, fontWeight: Typography.bold },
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
