/**
 * [v2.2] Cargar compras y pagos desde Excel: plantilla → subir → vista previa con
 * errores por fila → confirmar. Los comprobantes ya registrados no se duplican.
 */
import React, { useState } from 'react';
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, Alert, ActivityIndicator } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import * as DocumentPicker from 'expo-document-picker';
import Toast from 'react-native-toast-message';

import { comprasApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { useCompraBorrador } from '../../store/compraBorradorStore';
import { useCatalogos } from '../../components/compras/useCatalogos';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { MIME_XLSX, compartirArchivo, dinero, isoAFecha, nombreMedio } from '../../utils/compras';
import type { BorradorCompra, PrevisualizacionExcel, ResultadoLote } from '../../types/compras';
import { Ayuda } from '../../components/common/Ayuda';

const PASOS = [
  'Descarga la plantilla de compras.',
  'Llena las hojas Comprobantes, Detalle (opcional) y Pagos (opcional). Borra las filas de ejemplo.',
  'Súbela: verás lo que entendió la app y los errores de cada fila antes de guardar.',
];

export default function ImportarComprasScreen() {
  const router = useRouter();
  const { usuario } = useAuthStore();
  const cat = useCatalogos(usuario?.negocio_id);
  const ponerBorrador = useCompraBorrador((s) => s.poner);
  const [prev, setPrev] = useState<PrevisualizacionExcel | null>(null);
  const [omitir, setOmitir] = useState<Set<number>>(new Set());
  const [cargando, setCargando] = useState<string | null>(null);
  const [resultado, setResultado] = useState<ResultadoLote | null>(null);

  const plantilla = async () => {
    try {
      setCargando('Generando plantilla…');
      const r = await comprasApi.plantillaExcel();
      await compartirArchivo(r.data, 'plantilla_compras_caseritoai.xlsx', MIME_XLSX);
    } catch (e: any) { Toast.show({ type: 'error', text1: 'No se pudo generar la plantilla', text2: e?.message }); }
    finally { setCargando(null); }
  };

  const subir = async () => {
    const r = await DocumentPicker.getDocumentAsync({ type: [MIME_XLSX, 'application/vnd.ms-excel', '*/*'], copyToCacheDirectory: true });
    if (r.canceled || !r.assets?.[0]) return;
    const a = r.assets[0];
    setCargando('Leyendo el Excel…');
    setResultado(null);
    try {
      const res = await comprasApi.importarExcel({ uri: a.uri, name: a.name || 'compras.xlsx', mimeType: a.mimeType });
      const p: PrevisualizacionExcel = res.data;
      setPrev(p);
      setOmitir(new Set(p.compras.map((c, i) => (c.ya_registrada_id ? i : -1)).filter((i) => i >= 0)));
      if (!p.compras.length && !p.pagos.length && !p.errores.length) Alert.alert('Excel vacío', 'No hay filas para cargar. ¿Borraste los ejemplos y llenaste tus compras?');
    } catch (e: any) { Alert.alert('No se pudo leer el Excel', mensajeErrorApi(e, 'Usa la plantilla de compras en formato .xlsx')); }
    finally { setCargando(null); }
  };

  const confirmar = async () => {
    if (!prev) return;
    const compras = prev.compras.filter((_, i) => !omitir.has(i)).map((b) => ({
      ...(b.proveedor_id ? { proveedor_id: b.proveedor_id } : { proveedor: b.proveedor }),
      tipo_comprobante: b.tipo_comprobante, serie: b.serie, numero: b.numero, fecha_emision: b.fecha_emision,
      moneda: b.moneda, tipo_cambio: b.tipo_cambio, condicion: b.condicion, fecha_vencimiento: b.fecha_vencimiento,
      total: b.total, impuesto: b.impuesto, medio_pago: b.medio_pago, descripcion: b.descripcion, origen: 'EXCEL', lineas: b.lineas,
    }));
    setCargando('Guardando…');
    try {
      const r = await comprasApi.confirmarLote({ compras, pagos: prev.pagos });
      setResultado(r.data);
      setPrev(null);
      Toast.show({ type: 'success', text1: `${r.data.creadas} compra(s) y ${r.data.pagos} pago(s) cargados` });
    } catch (e: any) { Alert.alert('No se pudo guardar', mensajeErrorApi(e, 'Intenta de nuevo')); }
    finally { setCargando(null); }
  };

  const revisar = (b: BorradorCompra) => {
    ponerBorrador({ ...b, origen: 'EXCEL' });
    router.push({ pathname: '/compras/nueva', params: { borrador: '1' } });
  };

  const aCargar = prev ? prev.compras.length - omitir.size : 0;

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}><Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} /></TouchableOpacity>
        <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.titulo, { flexShrink: 1 }]} numberOfLines={2}>Compras desde Excel</Text><Ayuda id="importarCompras" /></View>
        <View style={{ width: moderateScale(22) }} />
      </View>
      <ScrollView contentContainerStyle={styles.scroll}>
        {PASOS.map((p, i) => (
          <View key={i} style={styles.paso}><Text style={styles.pasoNum}>{i + 1}</Text><Text style={styles.pasoTexto}>{p}</Text></View>
        ))}
        <View style={styles.botones}>
          <TouchableOpacity style={[styles.boton, styles.botonSecundario]} onPress={plantilla} disabled={!!cargando}>
            <Ionicons name="download-outline" size={18} color={Colors.primary} /><Text style={[styles.botonTexto, { color: Colors.primary }]}>Plantilla</Text>
          </TouchableOpacity>
          <TouchableOpacity style={styles.boton} onPress={subir} disabled={!!cargando}>
            <Ionicons name="cloud-upload-outline" size={18} color={Colors.white} /><Text style={styles.botonTexto}>Subir Excel</Text>
          </TouchableOpacity>
        </View>
        {cargando && <View style={styles.cargando}><ActivityIndicator color={Colors.primary} /><Text style={styles.ayuda}>{cargando}</Text></View>}

        {resultado && (
          <View style={styles.card}>
            <Text style={styles.seccion}>Carga terminada</Text>
            <Text style={styles.ok}>✓ {resultado.creadas} compra(s) y {resultado.pagos} pago(s) guardados</Text>
            {resultado.omitidas.length > 0 && <Text style={styles.ayuda}>Ya estaban registrados ({resultado.omitidas.length}):{'\n'}{resultado.omitidas.join('\n')}</Text>}
            {resultado.errores.length > 0 && <Text style={styles.errorTexto}>No se guardaron:{'\n'}{resultado.errores.join('\n')}</Text>}
            <TouchableOpacity onPress={() => router.replace('/cuentas-por-pagar')}><Text style={styles.link}>Ver cuentas por pagar</Text></TouchableOpacity>
          </View>
        )}

        {prev && (
          <>
            {prev.errores.length > 0 && (
              <View style={[styles.card, { borderLeftWidth: 3, borderLeftColor: Colors.danger }]}>
                <Text style={styles.seccion}>Filas con error ({prev.errores.length}) — no se cargarán</Text>
                {prev.errores.slice(0, 40).map((e, i) => <Text key={i} style={styles.errorTexto}>{e.hoja}, fila {e.fila}: {e.error}</Text>)}
                <Text style={styles.ayuda}>Corrígelas en el Excel y vuelve a subirlo: lo ya cargado no se duplica.</Text>
              </View>
            )}
            <Text style={styles.seccion}>Comprobantes ({prev.compras.length})</Text>
            {prev.compras.map((b, i) => {
              const fuera = omitir.has(i);
              const total = b.total ?? b.lineas.reduce((a, l) => a + l.cantidad * l.costo_unitario, 0);
              return (
                <View key={i} style={[styles.card, fuera && { opacity: 0.5 }]}>
                  <View style={styles.filaTop}>
                    <TouchableOpacity onPress={() => setOmitir((s) => { const n = new Set(s); n.has(i) ? n.delete(i) : n.add(i); return n; })}>
                      <Ionicons name={fuera ? 'square-outline' : 'checkbox'} size={22} color={Colors.primary} />
                    </TouchableOpacity>
                    <View style={{ flex: 1 }}>
                      <Text style={styles.nombre}>{b.proveedor?.nombre || 'Proveedor'}{b.proveedor_encontrado ? '' : ' (nuevo)'}</Text>
                      <Text style={styles.ayuda}>{cat?.comprobantes.find((c) => c.codigo === b.tipo_comprobante)?.nombre} {b.serie ? `${b.serie}-` : ''}{b.numero || 's/n'} · {isoAFecha(b.fecha_emision)} · {b.condicion === 'CREDITO' ? `crédito${b.fecha_vencimiento ? ' al ' + isoAFecha(b.fecha_vencimiento) : ''}` : 'contado'}</Text>
                      <Text style={styles.ayuda}>{b.lineas.length} producto(s){b.lineas.some((l) => !l.producto_id) ? ` · ${b.lineas.filter((l) => !l.producto_id).length} por asociar` : ''}</Text>
                    </View>
                    <Text style={styles.monto}>{dinero(total, cat, b.moneda)}</Text>
                  </View>
                  {(b.avisos || []).map((a, j) => <Text key={j} style={styles.aviso}>• {a}</Text>)}
                  <TouchableOpacity onPress={() => revisar(b)}><Text style={styles.link}>Revisar y guardar uno por uno</Text></TouchableOpacity>
                </View>
              );
            })}
            {prev.pagos.length > 0 && <Text style={styles.seccion}>Pagos ({prev.pagos.length})</Text>}
            {prev.pagos.map((p, i) => (
              <View key={i} style={[styles.card, styles.filaTop]}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.nombre}>{p.proveedor?.nombre}{p.proveedor_id ? '' : ' (se busca entre los nuevos)'}</Text>
                  <Text style={styles.ayuda}>{isoAFecha(p.fecha)} · {nombreMedio(p.medio_pago)}{p.numero ? ` · a ${p.serie ? p.serie + '-' : ''}${p.numero}` : ' · automático'}</Text>
                </View>
                <Text style={[styles.monto, { color: Colors.secondary }]}>{dinero(p.monto, cat)}</Text>
              </View>
            ))}
            <TouchableOpacity style={[styles.guardar, (!aCargar && !prev.pagos.length) && { opacity: 0.5 }]} onPress={confirmar} disabled={!!cargando || (!aCargar && !prev.pagos.length)}>
              <Text style={styles.guardarTexto}>Guardar {aCargar} compra(s){prev.pagos.length ? ` y ${prev.pagos.length} pago(s)` : ''}</Text>
            </TouchableOpacity>
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl * 2 },
  paso: { flexDirection: 'row', gap: Spacing.sm, marginBottom: Spacing.sm },
  pasoNum: { width: 24, height: 24, borderRadius: 12, backgroundColor: Colors.primary, color: Colors.white, textAlign: 'center', lineHeight: 24, fontWeight: '700' },
  pasoTexto: { flex: 1, color: Colors.textPrimary, fontSize: Typography.sm, lineHeight: 20 },
  botones: { flexDirection: 'row', gap: Spacing.sm, marginVertical: Spacing.md },
  boton: { flex: 1, flexDirection: 'row', gap: Spacing.xs, alignItems: 'center', justifyContent: 'center', backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.sm },
  botonSecundario: { backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.primary },
  botonTexto: { color: Colors.white, fontWeight: '700' },
  cargando: { flexDirection: 'row', gap: Spacing.sm, justifyContent: 'center', alignItems: 'center', marginBottom: Spacing.md },
  card: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.sm, ...Shadow.sm },
  filaTop: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  nombre: { fontSize: Typography.base, fontWeight: '600', color: Colors.textPrimary },
  monto: { fontWeight: '700', color: Colors.textPrimary },
  seccion: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary, marginTop: Spacing.md, marginBottom: Spacing.sm },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary },
  aviso: { fontSize: Typography.sm, color: Colors.warning, marginTop: 2 },
  errorTexto: { fontSize: Typography.sm, color: Colors.danger, marginBottom: 2 },
  ok: { color: Colors.secondary, fontWeight: '700', marginBottom: Spacing.sm },
  link: { color: Colors.primary, fontWeight: '700', fontSize: Typography.sm, marginTop: Spacing.xs },
  guardar: { backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.md, alignItems: 'center', marginTop: Spacing.lg },
  guardarTexto: { color: Colors.white, fontWeight: '700', fontSize: Typography.base },
});
