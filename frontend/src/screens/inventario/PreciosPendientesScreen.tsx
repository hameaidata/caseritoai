/**
 * [v2.2] Productos sin precio (solo administrador).
 * - Bloqueados: creados desde una compra; no se venden hasta tener precio.
 * - Precio 0 (productos antiguos): se venden, solo se marcan.
 * - A pérdida: el costo ya alcanzó al precio de venta.
 * El precio lo pone siempre el administrador: aquí mismo o con el Excel de pendientes.
 */
import React, { useCallback, useState } from 'react';
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, TextInput, Alert, ActivityIndicator, RefreshControl } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter, useFocusEffect } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import * as DocumentPicker from 'expo-document-picker';
import Toast from 'react-native-toast-message';

import { inventarioApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { useCatalogos } from '../../components/compras/useCatalogos';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { MIME_XLSX, aNumero, compartirArchivo, dinero } from '../../utils/compras';
import type { FilaPrecio, ProductoPrecio, ResultadoPrecios } from '../../types/compras';
import { soloDecimal } from '../../utils/numeros';
import { Ayuda } from '../../components/common/Ayuda';

const GRUPOS: { motivo: ProductoPrecio['motivo']; titulo: string; ayuda: string; color: string }[] = [
  { motivo: 'BLOQUEADO', titulo: '🔒 Bloqueados para la venta', ayuda: 'Llegaron en una compra y aún no tienen precio.', color: Colors.warning },
  { motivo: 'PERDIDA', titulo: '⚠ Se venden a pérdida', ayuda: 'El costo ya es igual o mayor que el precio.', color: Colors.danger },
  { motivo: 'SIN_PRECIO', titulo: 'Con precio 0', ayuda: 'Productos antiguos: se venden, pero conviene ponerles precio.', color: Colors.textSecondary },
];

export default function PreciosPendientesScreen() {
  const router = useRouter();
  const { usuario } = useAuthStore();
  const cat = useCatalogos(usuario?.negocio_id);
  const [lista, setLista] = useState<ProductoPrecio[] | null>(null);
  const [precios, setPrecios] = useState<Record<string, string>>({});
  const [vista, setVista] = useState<FilaPrecio[] | null>(null);   // vista previa del Excel
  const [ocupado, setOcupado] = useState<string | null>(null);
  const [refrescando, setRefrescando] = useState(false);

  const cargar = async () => {
    try { setLista((await inventarioApi.preciosPendientes()).data); }
    catch (e: any) { Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'No se pudo cargar') }); }
    finally { setRefrescando(false); }
  };
  useFocusEffect(useCallback(() => { cargar(); }, []));

  const mostrarResultado = (r: ResultadoPrecios) => {
    Toast.show({ type: 'success', text1: `${r.actualizados} precio(s) guardado(s)`, text2: r.desbloqueados ? `${r.desbloqueados} producto(s) ya se pueden vender` : undefined });
    if (r.a_perdida.length) Alert.alert('Atención', `Estos productos siguen con precio igual o menor que su costo:\n${r.a_perdida.join('\n')}`);
  };

  const guardar = async () => {
    const items = Object.entries(precios).map(([producto_id, v]) => ({ producto_id, precio_venta: aNumero(v) || 0 })).filter((i) => i.precio_venta > 0);
    if (!items.length) return Alert.alert('Precios', 'Escribe al menos un precio.');
    setOcupado('Guardando…');
    try {
      mostrarResultado((await inventarioApi.guardarPrecios(items, 'MANUAL')).data);
      setPrecios({});
      cargar();
    } catch (e: any) { Alert.alert('No se pudo guardar', mensajeErrorApi(e, 'Intenta de nuevo')); }
    finally { setOcupado(null); }
  };

  const descargarExcel = async () => {
    setOcupado('Generando Excel…');
    try {
      const r = await inventarioApi.preciosExcel();
      await compartirArchivo(r.data, 'precios_pendientes.xlsx', MIME_XLSX);
    } catch (e: any) { Toast.show({ type: 'error', text1: 'No se pudo generar el Excel', text2: e?.message }); }
    finally { setOcupado(null); }
  };

  const subirExcel = async () => {
    const r = await DocumentPicker.getDocumentAsync({ type: [MIME_XLSX, '*/*'], copyToCacheDirectory: true });
    if (r.canceled || !r.assets?.[0]) return;
    const a = r.assets[0];
    setOcupado('Leyendo el Excel…');
    try {
      const filas: FilaPrecio[] = (await inventarioApi.importarPreciosExcel({ uri: a.uri, name: a.name || 'precios.xlsx', mimeType: a.mimeType })).data;
      if (!filas.length) Alert.alert('Excel', 'No encontré precios nuevos. Llena la columna "PRECIO DE VENTA NUEVO".');
      else setVista(filas);
    } catch (e: any) { Alert.alert('No se pudo leer', mensajeErrorApi(e, 'Usa el Excel descargado desde esta pantalla')); }
    finally { setOcupado(null); }
  };

  const aplicarExcel = async () => {
    const items = (vista || []).filter((f) => !f.error && f.producto_id && f.precio_nuevo).map((f) => ({ producto_id: f.producto_id!, precio_venta: f.precio_nuevo! }));
    if (!items.length) return setVista(null);
    setOcupado('Guardando…');
    try {
      mostrarResultado((await inventarioApi.guardarPrecios(items, 'EXCEL')).data);
      setVista(null);
      cargar();
    } catch (e: any) { Alert.alert('No se pudo guardar', mensajeErrorApi(e, 'Intenta de nuevo')); }
    finally { setOcupado(null); }
  };

  const escritos = Object.values(precios).filter((v) => (aNumero(v) || 0) > 0).length;

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}><Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} /></TouchableOpacity>
        <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.titulo, { flexShrink: 1 }]} numberOfLines={2}>Productos sin precio</Text><Ayuda id="preciosPendientes" /></View>
        <View style={{ width: moderateScale(22) }} />
      </View>
      <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled"
        refreshControl={<RefreshControl refreshing={refrescando} onRefresh={() => { setRefrescando(true); cargar(); }} />}>
        <View style={styles.excel}>
          <Text style={styles.ayuda}>¿Son muchos? Descarga solo estos productos en Excel, completa la columna de precio y súbelo.</Text>
          <View style={{ flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.sm }}>
            <TouchableOpacity style={styles.botonSec} onPress={descargarExcel} disabled={!!ocupado}><Ionicons name="download-outline" size={16} color={Colors.primary} /><Text style={styles.botonSecTexto}>Descargar Excel</Text></TouchableOpacity>
            <TouchableOpacity style={styles.botonSec} onPress={subirExcel} disabled={!!ocupado}><Ionicons name="cloud-upload-outline" size={16} color={Colors.primary} /><Text style={styles.botonSecTexto}>Subir precios</Text></TouchableOpacity>
          </View>
        </View>
        {ocupado && <View style={styles.ocupado}><ActivityIndicator color={Colors.primary} /><Text style={styles.ayuda}>{ocupado}</Text></View>}

        {vista && (
          <View style={styles.card}>
            <Text style={styles.seccion}>Vista previa del Excel</Text>
            {vista.map((f, i) => (
              <View key={i} style={styles.filaVista}>
                <Text style={[styles.nombre, { flex: 1 }]} numberOfLines={1}>{f.nombre}</Text>
                {f.error ? <Text style={styles.error}>{f.error}</Text> : (
                  <Text style={styles.nombre}>{dinero(f.precio_actual, cat)} → {dinero(f.precio_nuevo, cat)}{f.costo_por_unidad && f.precio_nuevo! <= f.costo_por_unidad ? ' ⚠' : ''}</Text>
                )}
              </View>
            ))}
            <View style={{ flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.md }}>
              <TouchableOpacity style={[styles.boton, { flex: 1, backgroundColor: Colors.gray400 }]} onPress={() => setVista(null)}><Text style={styles.botonTexto}>Cancelar</Text></TouchableOpacity>
              <TouchableOpacity style={[styles.boton, { flex: 1 }]} onPress={aplicarExcel}>
                <Text style={styles.botonTexto}>Aplicar {vista.filter((f) => !f.error).length} precio(s)</Text>
              </TouchableOpacity>
            </View>
          </View>
        )}

        {lista === null ? <ActivityIndicator color={Colors.primary} style={{ marginTop: Spacing.lg }} /> : lista.length === 0 ? (
          <Text style={styles.vacio}>Todos tus productos tienen precio. 🎉</Text>
        ) : GRUPOS.map((g) => {
          const items = lista.filter((p) => p.motivo === g.motivo);
          if (!items.length) return null;
          return (
            <View key={g.motivo}>
              <Text style={[styles.seccion, { color: g.color }]}>{g.titulo} ({items.length})</Text>
              <Text style={styles.ayuda}>{g.ayuda}</Text>
              {items.map((p) => {
                const v = aNumero(precios[p.producto_id] || '') || 0;
                const bajo = v > 0 && p.costo_por_unidad > 0 && v <= p.costo_por_unidad;
                return (
                  <View key={p.producto_id} style={styles.card}>
                    <View style={{ flexDirection: 'row', alignItems: 'center', gap: Spacing.sm }}>
                      <View style={{ flex: 1 }}>
                        <Text style={styles.nombre}>{p.nombre}</Text>
                        <Text style={styles.ayuda}>
                          Costo {dinero(p.costo_por_unidad, cat)}/{p.unidad_venta.toLowerCase()} · stock {p.stock_actual}
                          {p.precio_venta ? ` · precio ${dinero(p.precio_venta, cat)}` : ''}{p.ultimo_proveedor ? ` · ${p.ultimo_proveedor}` : ''}
                        </Text>
                        {v > 0 && p.costo_por_unidad > 0 && (
                          <Text style={[styles.ayuda, bajo && { color: Colors.danger, fontWeight: '700' }]}>
                            {bajo ? '⚠ Menor o igual al costo' : `Ganas ${dinero(v - p.costo_por_unidad, cat)} por unidad`}
                          </Text>
                        )}
                      </View>
                      <TextInput style={styles.input} value={precios[p.producto_id] || ''} keyboardType="decimal-pad"
                        placeholder="Precio" placeholderTextColor={Colors.gray400}
                        onChangeText={(t) => setPrecios((x) => ({ ...x, [p.producto_id]: soloDecimal(t) }))} />
                    </View>
                  </View>
                );
              })}
            </View>
          );
        })}
      </ScrollView>
      {escritos > 0 && (
        <TouchableOpacity style={styles.guardar} onPress={guardar} disabled={!!ocupado}>
          <Text style={styles.botonTexto}>Guardar {escritos} precio(s)</Text>
        </TouchableOpacity>
      )}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl * 3 },
  excel: { backgroundColor: Colors.secondaryLight, borderRadius: Radius.md, padding: Spacing.md },
  botonSec: { flex: 1, flexDirection: 'row', gap: 4, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: Colors.primary,
              borderRadius: Radius.md, paddingVertical: Spacing.sm, backgroundColor: Colors.white },
  botonSecTexto: { color: Colors.primary, fontWeight: '700', fontSize: Typography.sm },
  ocupado: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'center', justifyContent: 'center', marginTop: Spacing.md },
  seccion: { fontSize: Typography.base, fontWeight: '700', marginTop: Spacing.lg, marginBottom: 2, color: Colors.textPrimary },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary },
  card: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.sm, marginTop: Spacing.sm, ...Shadow.sm },
  nombre: { fontSize: Typography.base, fontWeight: '600', color: Colors.textPrimary },
  input: { width: 90, borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md, paddingHorizontal: Spacing.sm, paddingVertical: 8,
           fontSize: Typography.base, color: Colors.textPrimary, textAlign: 'right' },
  filaVista: { flexDirection: 'row', gap: Spacing.sm, paddingVertical: 4, borderBottomWidth: 1, borderBottomColor: Colors.gray100 },
  error: { color: Colors.danger, fontSize: Typography.sm, flex: 1, textAlign: 'right' },
  boton: { backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.sm, alignItems: 'center' },
  botonTexto: { color: Colors.white, fontWeight: '700' },
  vacio: { textAlign: 'center', color: Colors.textSecondary, marginTop: Spacing.xl },
  guardar: { position: 'absolute', left: Spacing.md, right: Spacing.md, bottom: Spacing.lg, backgroundColor: Colors.secondary,
             borderRadius: Radius.md, paddingVertical: Spacing.md, alignItems: 'center', ...Shadow.md },
});
