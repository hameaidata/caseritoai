/**
 * Detalle de una venta.
 * [v2.2]
 * - Pagos por método (pago dividido, fiado parcial).
 * - Corregir: pago (2 toques) o productos. El empleado solo puede ventas de hoy y sin
 *   cambiar precios; el administrador, siempre.
 * - Anular: solo el administrador, con motivo. El empleado "Solicita anulación" y el
 *   administrador aprueba (anula) o rechaza desde aquí.
 * - Historial de cambios (quién, cuándo, qué había antes).
 */
import React, { useCallback, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity, Alert, ActivityIndicator, RefreshControl, TextInput,
} from 'react-native';
import { Modal } from '../../src/components/common/Modal';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter, useLocalSearchParams, useFocusEffect } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { ventasApi, clientesApi } from '../../src/services/api';
import { useAuthStore } from '../../src/store/authStore';
import { EditorPagos, PagosForm, ClienteSel, pagosIniciales, pagosParaEnviar, errorPagos, METODOS_VENTA } from '../../src/components/ventas/EditorPagos';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../src/theme';
import { mensajeErrorApi } from '../../src/utils/mensajeErrorApi';
import { Ayuda } from '../../src/components/common/Ayuda';

const MOTIVOS_ANULAR = ['El cliente devolvió todo', 'Venta registrada dos veces', 'Error al registrar', 'Producto en mal estado'];
const MOTIVOS_PAGO = ['Me equivoqué de método', 'El cliente cambió de método', 'Pagó con dos métodos'];
const COLOR_METODO: Record<string, string> = Object.fromEntries(METODOS_VENTA.map((m) => [m.value, m.color]));
const NOMBRE_METODO: Record<string, string> = { ...Object.fromEntries(METODOS_VENTA.map((m) => [m.value, m.label])), MIXTO: 'Mixto' };
const TIPO_CAMBIO: Record<string, string> = {
  PAGO: 'Corrigió el pago', PRODUCTOS: 'Corrigió productos', SOLICITUD_ANULACION: 'Pidió anular',
  RECHAZO_ANULACION: 'Rechazó la anulación', ANULACION: 'Anuló la venta',
};
const s2 = (n: any) => `S/${Number(n || 0).toFixed(2)}`;

export default function VentaDetalleScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const esAdmin = useAuthStore((s) => s.usuario?.es_admin ?? false);
  const [venta, setVenta] = useState<any>(null);
  const [historial, setHistorial] = useState<any[]>([]);
  const [refrescando, setRefrescando] = useState(false);
  const [modalPago, setModalPago] = useState(false);
  const [pagos, setPagos] = useState<PagosForm>(pagosIniciales());
  const [cliente, setCliente] = useState<ClienteSel | null>(null);
  const [motivoPago, setMotivoPago] = useState<string | null>(null);
  const [modalMotivo, setModalMotivo] = useState<'ANULAR' | 'SOLICITAR' | null>(null);
  const [motivo, setMotivo] = useState('');
  const [enviando, setEnviando] = useState(false);

  const cargar = async () => {
    try {
      const [v, h] = await Promise.all([ventasApi.obtener(id!), ventasApi.historial(id!).catch(() => ({ data: [] }))]);
      setVenta(v.data);
      setHistorial(h.data);
    } catch { Alert.alert('Error', 'No se pudo cargar la venta'); }
    finally { setRefrescando(false); }
  };
  useFocusEffect(useCallback(() => { cargar(); }, [id]));

  const abrirCorregirPago = async () => {
    const ps = venta.pagos || [];
    setPagos(ps.length > 1 ? { dividido: true, items: ps.map((p: any) => ({ metodo: p.metodo, monto: String(p.monto) })) }
      : pagosIniciales(ps[0]?.metodo && ps[0].metodo !== 'MIXTO' ? ps[0].metodo : 'EFECTIVO'));
    setCliente(null);
    if (venta.cliente_id) {
      try { const c = (await clientesApi.obtener(venta.cliente_id)).data; setCliente({ id: c.id, nombre: c.nombre }); } catch { /* */ }
    }
    setMotivoPago(null);
    setModalPago(true);
  };

  const guardarPago = async () => {
    const total = Number(venta.total);
    const err = errorPagos(pagos, total, cliente);
    if (err) return Toast.show({ type: 'error', text1: err });
    setEnviando(true);
    try {
      const r = await ventasApi.corregirPago(id!, { pagos: pagosParaEnviar(pagos, total), cliente_id: cliente?.id, motivo: motivoPago || undefined });
      setVenta(r.data);
      setModalPago(false);
      Toast.show({ type: 'success', text1: 'Pago corregido ✓' });
      cargar();
    } catch (e: any) { Alert.alert('No se pudo corregir', mensajeErrorApi(e, 'Intenta de nuevo')); }
    finally { setEnviando(false); }
  };

  const confirmarMotivo = async () => {
    if (motivo.trim().length < 3) return Toast.show({ type: 'error', text1: 'Indica el motivo' });
    setEnviando(true);
    try {
      if (modalMotivo === 'ANULAR') {
        await ventasApi.anularConMotivo(id!, motivo.trim());
        Toast.show({ type: 'success', text1: 'Venta anulada', text2: 'El stock fue restaurado' });
      } else {
        await ventasApi.solicitarAnulacion(id!, motivo.trim());
        Toast.show({ type: 'success', text1: 'Solicitud enviada', text2: 'El administrador la revisará' });
      }
      setModalMotivo(null);
      cargar();
    } catch (e: any) { Alert.alert('No se pudo completar', mensajeErrorApi(e, 'Intenta de nuevo')); }
    finally { setEnviando(false); }
  };

  const rechazar = () => Alert.alert('Rechazar solicitud', 'La venta sigue activa.', [
    { text: 'Cancelar', style: 'cancel' },
    { text: 'Rechazar', onPress: async () => {
      try { setVenta((await ventasApi.rechazarAnulacion(id!)).data); cargar(); }
      catch (e: any) { Alert.alert('Error', mensajeErrorApi(e, 'Intenta de nuevo')); }
    } },
  ]);

  if (!venta) return <SafeAreaView style={styles.safe}><ActivityIndicator style={{ marginTop: Spacing.xl }} color={Colors.primary} /></SafeAreaView>;

  const anulada = venta.estado === 'ANULADA';
  const fecha = new Date(venta.created_at);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}><Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} /></TouchableOpacity>
        <View style={{ alignItems: 'center' }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.titulo, { flexShrink: 1 }]} numberOfLines={2}>{venta.codigo}</Text><Ayuda id="ventaDetalle" /></View>
          <Text style={styles.ayuda}>{fecha.toLocaleDateString('es-PE', { day: '2-digit', month: 'short', year: 'numeric' })} · {fecha.toLocaleTimeString('es-PE', { hour: '2-digit', minute: '2-digit' })}</Text>
        </View>
        <View style={{ width: moderateScale(22) }} />
      </View>
      <ScrollView contentContainerStyle={styles.scroll} refreshControl={<RefreshControl refreshing={refrescando} onRefresh={() => { setRefrescando(true); cargar(); }} />}>
        <View style={styles.badges}>
          {anulada && <Badge texto="Anulada" color={Colors.danger} />}
          {venta.corregida && !anulada && <Badge texto="Corregida" color={Colors.warning} />}
          {venta.anulacion_solicitada && <Badge texto="Anulación solicitada" color={Colors.danger} />}
          {venta.monto_fiado > 0 && <Badge texto={`Fiado ${s2(venta.monto_fiado)}`} color={Colors.danger} />}
        </View>

        {venta.anulacion_solicitada && (
          <View style={[styles.card, { borderLeftWidth: 3, borderLeftColor: Colors.danger }]}>
            <Text style={styles.negrita}>Se pidió anular esta venta</Text>
            <Text style={styles.ayuda}>Motivo: {venta.anulacion_motivo}</Text>
            {esAdmin && (
              <View style={styles.fila}>
                <TouchableOpacity style={[styles.boton, { flex: 1, backgroundColor: Colors.gray400 }]} onPress={rechazar}><Text style={styles.botonTexto}>Rechazar</Text></TouchableOpacity>
                <TouchableOpacity style={[styles.boton, { flex: 1, backgroundColor: Colors.danger }]}
                  onPress={() => { setMotivo(venta.anulacion_motivo || ''); setModalMotivo('ANULAR'); }}><Text style={styles.botonTexto}>Aprobar y anular</Text></TouchableOpacity>
              </View>
            )}
          </View>
        )}
        {anulada && venta.anulacion_motivo && <Text style={[styles.ayuda, { marginBottom: Spacing.sm }]}>Motivo de anulación: {venta.anulacion_motivo}</Text>}

        <View style={styles.card}>
          <Text style={styles.seccion}>Productos</Text>
          {venta.detalles.map((d: any) => (
            <View key={d.id} style={styles.linea}>
              <Text style={[styles.texto, { flex: 1 }]} numberOfLines={2}>{Number(d.cantidad)} × {d.descripcion}</Text>
              <Text style={styles.texto}>{s2(d.subtotal)}</Text>
            </View>
          ))}
          <View style={[styles.linea, { borderBottomWidth: 0, marginTop: Spacing.xs }]}>
            <Text style={styles.negrita}>Total</Text><Text style={styles.total}>{s2(venta.total)}</Text>
          </View>
        </View>

        <View style={styles.card}>
          <Text style={styles.seccion}>Pago</Text>
          {(venta.pagos || []).map((p: any, i: number) => (
            <View key={i} style={styles.linea}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, flex: 1 }}>
                <View style={[styles.punto, { backgroundColor: COLOR_METODO[p.metodo] || Colors.gray400 }]} />
                <Text style={styles.texto}>{NOMBRE_METODO[p.metodo] || p.metodo}{p.referencia ? ` · Op. ${p.referencia}` : ''}</Text>
              </View>
              <Text style={styles.texto}>{s2(p.monto)}</Text>
            </View>
          ))}
        </View>

        {!anulada && (
          <View style={styles.acciones}>
            {venta.puede_corregir ? (
              <>
                <Accion icono="swap-horizontal-outline" texto="Corregir pago" onPress={abrirCorregirPago} />
                <Accion icono="create-outline" texto="Corregir productos" onPress={() => router.push({ pathname: '/ventas/nueva', params: { ventaId: venta.id } })} />
              </>
            ) : (
              <Text style={styles.ayuda}>Solo el administrador puede corregir ventas de días anteriores.</Text>
            )}
            {esAdmin
              ? <Accion icono="trash-outline" texto="Anular venta" color={Colors.danger} onPress={() => { setMotivo(''); setModalMotivo('ANULAR'); }} />
              : !venta.anulacion_solicitada && <Accion icono="hand-left-outline" texto="Solicitar anulación" color={Colors.danger} onPress={() => { setMotivo(''); setModalMotivo('SOLICITAR'); }} />}
          </View>
        )}

        {historial.length > 0 && (
          <View style={styles.card}>
            <Text style={styles.seccion}>Historial de cambios</Text>
            {historial.map((h, i) => (
              <View key={i} style={{ paddingVertical: 6, borderBottomWidth: 1, borderBottomColor: Colors.gray100 }}>
                <Text style={styles.negrita}>{TIPO_CAMBIO[h.tipo] || h.tipo} · {h.usuario || '—'}</Text>
                <Text style={styles.ayuda}>{new Date(h.fecha).toLocaleString('es-PE')}{h.motivo ? ` · ${h.motivo}` : ''}</Text>
                {h.antes && h.despues && h.tipo === 'PAGO' && (
                  <Text style={styles.ayuda}>
                    {h.antes.pagos.map((p: any) => `${NOMBRE_METODO[p.metodo] || p.metodo} ${s2(p.monto)}`).join(' + ')} → {h.despues.pagos.map((p: any) => `${NOMBRE_METODO[p.metodo] || p.metodo} ${s2(p.monto)}`).join(' + ')}
                  </Text>
                )}
                {h.antes && h.despues && h.tipo === 'PRODUCTOS' && <Text style={styles.ayuda}>Total {s2(h.antes.total)} → {s2(h.despues.total)}</Text>}
              </View>
            ))}
          </View>
        )}
      </ScrollView>

      {/* Corregir pago */}
      <Modal visible={modalPago} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => setModalPago(false)}>
        <SafeAreaView style={styles.safe} edges={['top']}>
          <View style={styles.header}>
            <TouchableOpacity onPress={() => setModalPago(false)}><Ionicons name="close" size={24} color={Colors.textPrimary} /></TouchableOpacity>
            <Text style={styles.titulo}>Corregir pago · {s2(venta.total)}</Text>
            <TouchableOpacity onPress={guardarPago} disabled={enviando}><Text style={[styles.link, enviando && { opacity: 0.4 }]}>Guardar</Text></TouchableOpacity>
          </View>
          <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
            <EditorPagos total={Number(venta.total)} valor={pagos} onCambiar={setPagos} cliente={cliente} onCliente={setCliente} />
            <Text style={[styles.seccion, { marginTop: Spacing.lg }]}>Motivo (opcional)</Text>
            <View style={styles.chips}>
              {MOTIVOS_PAGO.map((m) => (
                <TouchableOpacity key={m} style={[styles.chip, motivoPago === m && styles.chipActivo]} onPress={() => setMotivoPago(motivoPago === m ? null : m)}>
                  <Text style={[styles.chipTexto, motivoPago === m && { color: Colors.white }]}>{m}</Text>
                </TouchableOpacity>
              ))}
            </View>
          </ScrollView>
        </SafeAreaView>
      </Modal>

      {/* Motivo de anulación (obligatorio) */}
      <Modal visible={!!modalMotivo} transparent animationType="fade" onRequestClose={() => setModalMotivo(null)}>
        <View style={styles.fondo}>
          <View style={styles.dialogo}>
            <Text style={styles.seccion}>{modalMotivo === 'ANULAR' ? 'Anular venta' : 'Solicitar anulación'}</Text>
            <Text style={styles.ayuda}>{modalMotivo === 'ANULAR' ? 'Se devuelve el stock y se revierte el fiado. Queda en el historial.' : 'El administrador recibirá el aviso para aprobarla.'}</Text>
            <View style={[styles.chips, { marginTop: Spacing.sm }]}>
              {MOTIVOS_ANULAR.map((m) => (
                <TouchableOpacity key={m} style={[styles.chip, motivo === m && styles.chipActivo]} onPress={() => setMotivo(m)}>
                  <Text style={[styles.chipTexto, motivo === m && { color: Colors.white }]}>{m}</Text>
                </TouchableOpacity>
              ))}
            </View>
            <TextInput style={styles.input} value={motivo} onChangeText={setMotivo} placeholder="Motivo (obligatorio)" placeholderTextColor={Colors.gray400} />
            <View style={styles.fila}>
              <TouchableOpacity style={[styles.boton, { flex: 1, backgroundColor: Colors.gray400 }]} onPress={() => setModalMotivo(null)}><Text style={styles.botonTexto}>Cancelar</Text></TouchableOpacity>
              <TouchableOpacity style={[styles.boton, { flex: 1, backgroundColor: Colors.danger }, enviando && { opacity: 0.5 }]} onPress={confirmarMotivo} disabled={enviando}>
                <Text style={styles.botonTexto}>{modalMotivo === 'ANULAR' ? 'Anular' : 'Enviar'}</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

function Badge({ texto, color }: { texto: string; color: string }) {
  return <View style={[styles.badge, { backgroundColor: color + '20', borderColor: color }]}><Text style={[styles.badgeTexto, { color }]}>{texto}</Text></View>;
}

function Accion({ icono, texto, onPress, color = Colors.primary }: { icono: any; texto: string; onPress: () => void; color?: string }) {
  return (
    <TouchableOpacity style={[styles.accion, { borderColor: color }]} onPress={onPress}>
      <Ionicons name={icono} size={18} color={color} />
      <Text style={[styles.accionTexto, { color }]}>{texto}</Text>
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl * 2 },
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: Spacing.sm },
  badge: { paddingHorizontal: Spacing.sm, paddingVertical: 2, borderRadius: Radius.full, borderWidth: 1 },
  badgeTexto: { fontSize: Typography.sm, fontWeight: '700' },
  card: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, marginBottom: Spacing.md, ...Shadow.sm },
  seccion: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary, marginBottom: Spacing.sm },
  linea: { flexDirection: 'row', justifyContent: 'space-between', gap: Spacing.sm, paddingVertical: 6, borderBottomWidth: 1, borderBottomColor: Colors.gray100 },
  texto: { fontSize: Typography.base, color: Colors.textPrimary },
  negrita: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary },
  total: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary },
  punto: { width: 10, height: 10, borderRadius: 5 },
  acciones: { gap: Spacing.sm, marginBottom: Spacing.md },
  accion: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.xs, paddingVertical: Spacing.sm,
            borderRadius: Radius.md, borderWidth: 1, backgroundColor: Colors.white },
  accionTexto: { fontWeight: '700', fontSize: Typography.base },
  fila: { flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.md },
  boton: { backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.sm, alignItems: 'center' },
  botonTexto: { color: Colors.white, fontWeight: '700' },
  link: { color: Colors.primary, fontWeight: '700', fontSize: Typography.base },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  chip: { paddingVertical: 6, paddingHorizontal: Spacing.md, borderRadius: Radius.full, borderWidth: 1, borderColor: Colors.gray200, backgroundColor: Colors.white },
  chipActivo: { backgroundColor: Colors.primary, borderColor: Colors.primary },
  chipTexto: { fontSize: Typography.sm, color: Colors.textPrimary },
  fondo: { flex: 1, backgroundColor: 'rgba(0,0,0,0.4)', justifyContent: 'center', padding: Spacing.lg },
  dialogo: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.lg, width: '100%', maxWidth: 520,
             maxHeight: '90%', alignSelf: 'center' },
  input: { borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md, padding: Spacing.sm, fontSize: Typography.base,
           color: Colors.textPrimary, marginTop: Spacing.md },
});
