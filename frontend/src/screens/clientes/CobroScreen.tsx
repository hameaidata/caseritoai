/**
 * [v2.2] Cobro de deuda de un cliente: una pantalla propia, simple.
 *
 *   Debe S/50.00  →  [Todo]  o el monto  →  método (Efectivo ya elegido)  →  [Cobrar S/50.00 en Efectivo]
 *
 * - Cobrar toda la deuda en efectivo son 2 toques.
 * - "Quedará debiendo" se ve antes de confirmar; el cobro nunca pasa de la deuda.
 * - Yape/Plin: el QR con el monto se muestra ANTES de registrar (el cliente paga, se verifica y se confirma).
 * - Tras cobrar: saldo nuevo, Deshacer y constancia por WhatsApp.
 * - Dictar el monto por voz queda como opción secundaria.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity, TextInput, ActivityIndicator, Modal, Image, Linking, Alert, Clipboard,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { clientesApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { BotonVoz } from '../../components/common/BotonVoz';
import { EditorPagos, PagosForm, pagosIniciales, pagosParaEnviar, errorPagos, METODOS_VENTA } from '../../components/ventas/EditorPagos';
import { soloDecimal } from '../../utils/numeros';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { Ayuda } from '../../components/common/Ayuda';

const r2 = (n: number) => Math.round(n * 100) / 100;
const soles = (n: number) => `S/${n.toFixed(2)}`;
const etiqueta = (m: string) => METODOS_VENTA.find(x => x.value === m)?.label || m;

interface Hecho { movimientos: { id: string }[]; total: number; partes: { metodo: string; monto: number }[]; saldo: number }

export default function CobroScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { personalizacion, usuario } = useAuthStore();

  const [cliente, setCliente] = useState<{ nombre: string; celular?: string; saldo: number } | null>(null);
  const [cargando, setCargando] = useState(true);
  const [monto, setMonto] = useState('');
  const [pagos, setPagos] = useState<PagosForm>(pagosIniciales('EFECTIVO'));
  const [guardando, setGuardando] = useState(false);
  const [verVoz, setVerVoz] = useState(false);
  const [interpretando, setInterpretando] = useState(false);
  const [qr, setQr] = useState<{ tipo: 'YAPE' | 'PLIN'; monto: number } | null>(null);
  const [hecho, setHecho] = useState<Hecho | null>(null);
  const [deshaciendo, setDeshaciendo] = useState(false);
  const montoRef = useRef<TextInput>(null);

  const cargar = useCallback(async () => {
    try {
      const r = await clientesApi.obtener(id);
      setCliente({ nombre: r.data.nombre, celular: r.data.celular, saldo: parseFloat(r.data.saldo) || 0 });
    } catch {
      Toast.show({ type: 'error', text1: 'No se pudo cargar el cliente' });
    } finally {
      setCargando(false);
    }
  }, [id]);
  useEffect(() => { cargar(); }, [cargar]);

  const deuda = r2(Math.max(cliente?.saldo ?? 0, 0));
  const valor = r2(parseFloat(monto) || 0);
  const queda = r2(deuda - valor);
  const partes = useMemo(() => pagosParaEnviar(pagos, valor), [pagos, valor]);

  // Qué impide cobrar (null = listo)
  const problema = useMemo(() => {
    if (deuda <= 0) return 'Este cliente no tiene deuda pendiente';
    if (valor <= 0) return 'Escribe cuánto pagó';
    if (valor > deuda) return `No puede pagar más que la deuda (${soles(deuda)})`;
    return errorPagos(pagos, valor, null);
  }, [deuda, valor, pagos]);

  const textoBoton = valor > 0
    ? `Cobrar ${soles(valor)} ${partes.length > 1 ? `(${partes.map(p => etiqueta(p.metodo)).join(' + ')})` : `en ${etiqueta(partes[0]?.metodo || pagos.items[0].metodo)}`}`
    : 'Cobrar';

  // Partes por QR que se pueden mostrar antes de registrar
  const conQr = (['YAPE', 'PLIN'] as const)
    .map(m => ({ tipo: m, monto: r2(partes.filter(p => p.metodo === m).reduce((a, p) => a + p.monto, 0)) }))
    .filter(q => q.monto > 0 && (q.tipo === 'YAPE' ? personalizacion.yape_qr_base64 : personalizacion.plin_qr_base64));

  const cambiarMonto = (v: string) => {
    setMonto(soloDecimal(v));
    if (pagos.dividido) setPagos({ ...pagos, items: pagos.items.map(i => ({ ...i, monto: '' })) });
  };

  const interpretarVoz = async (audioBase64: string) => {
    setInterpretando(true);
    try {
      const r = await clientesApi.interpretarVoz({ audio_base64: audioBase64 });
      const total = r2((r.data.items || []).reduce((a: number, i: any) => a + Math.abs(Number(i.monto) || 0), 0));
      if (total > 0) {
        setMonto(String(total));
        setVerVoz(false);
        Toast.show({ type: 'info', text1: `Entendí ${soles(total)}`, text2: r.data.transcripcion ? `“${r.data.transcripcion}”` : undefined });
      } else {
        Toast.show({ type: 'info', text1: 'No entendí el monto', text2: 'Di por ejemplo: «me pagó veinte soles»' });
      }
    } catch (e: any) {
      if (!e?.manejado) Toast.show({ type: 'error', text1: e.response?.data?.detail || 'No se pudo interpretar el audio' });
    } finally {
      setInterpretando(false);
    }
  };

  const cobrar = async () => {
    if (problema || !cliente) { if (problema) Toast.show({ type: 'error', text1: problema }); return; }
    setGuardando(true);
    try {
      const r = await clientesApi.registrarCobro(id, {
        pagos: partes, descripcion: partes.length > 1 ? 'Abono (pago dividido)' : (valor >= deuda ? 'Pago total' : 'Abono'),
      });
      setHecho({ movimientos: r.data, total: valor, partes, saldo: r2(deuda - valor) });
    } catch (e: any) {
      if (!e?.manejado) Toast.show({ type: 'error', text1: e.response?.data?.detail || 'No se pudo registrar el cobro' });
      cargar();   // la deuda pudo cambiar en otro celular
    } finally {
      setGuardando(false);
    }
  };

  const deshacer = async () => {
    if (!hecho) return;
    setDeshaciendo(true);
    try {
      for (const m of hecho.movimientos) await clientesApi.eliminarMovimiento(id, m.id);
      Toast.show({ type: 'info', text1: 'Cobro anulado', text2: 'La deuda volvió a como estaba' });
      setHecho(null);
      await cargar();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: e.response?.data?.detail || 'No se pudo deshacer' });
    } finally {
      setDeshaciendo(false);
    }
  };

  const enviarConstancia = async () => {
    if (!hecho || !cliente) return;
    const detalle = hecho.partes.map(p => `${etiqueta(p.metodo)} ${soles(p.monto)}`).join(' + ');
    const negocio = usuario?.nombre_negocio ? ` — ${usuario.nombre_negocio}` : '';
    const mensaje = hecho.saldo > 0
      ? `Hola ${cliente.nombre}, recibimos tu pago de ${soles(hecho.total)} (${detalle}). Saldo pendiente: ${soles(hecho.saldo)}. ¡Gracias!${negocio}`
      : `Hola ${cliente.nombre}, recibimos tu pago de ${soles(hecho.total)} (${detalle}). Tu cuenta quedó al día. ¡Gracias!${negocio}`;
    const celular = (cliente.celular || '').replace(/\D/g, '');
    if (!celular) {
      Clipboard.setString(mensaje);
      Toast.show({ type: 'info', text1: 'El cliente no tiene celular', text2: 'La constancia se copió para pegarla donde quieras' });
      return;
    }
    const url = `whatsapp://send?phone=${celular.startsWith('51') ? '' : '51'}${celular}&text=${encodeURIComponent(mensaje)}`;
    if (await Linking.canOpenURL(url)) Linking.openURL(url);
    else {
      Clipboard.setString(mensaje);
      Alert.alert('WhatsApp no encontrado', 'La constancia se copió al portapapeles.');
    }
  };

  // ── Vistas ─────────────────────────────────────────────────────────────────

  if (cargando) {
    return <SafeAreaView style={styles.safe}><ActivityIndicator style={{ flex: 1 }} color={Colors.primary} size="large" /></SafeAreaView>;
  }

  const cabecera = (
    <View style={styles.header}>
      <TouchableOpacity onPress={() => router.back()} hitSlop={12}>
        <Ionicons name="arrow-back" size={moderateScale(24)} color={Colors.textPrimary} />
      </TouchableOpacity>
      <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.headerTitle, { flexShrink: 1 }]} numberOfLines={2}>Cobrar deuda</Text><Ayuda id="cobro" /></View>
      <View style={{ width: moderateScale(24) }} />
    </View>
  );

  // Cobro registrado
  if (hecho) {
    return (
      <SafeAreaView style={styles.safe} edges={['top']}>
        {cabecera}
        <ScrollView contentContainerStyle={styles.cuerpo}>
          <View style={styles.exitoBox}>
            <Ionicons name="checkmark-circle" size={moderateScale(56)} color={Colors.secondary} />
            <Text style={styles.exitoTitulo}>Cobro registrado</Text>
            <Text style={styles.exitoMonto}>{soles(hecho.total)}</Text>
            <Text style={styles.exitoDetalle}>{hecho.partes.map(p => `${etiqueta(p.metodo)} ${soles(p.monto)}`).join(' · ')}</Text>
            <View style={[styles.saldoChip, hecho.saldo <= 0 && styles.saldoChipOk]}>
              <Text style={[styles.saldoChipTexto, hecho.saldo <= 0 && { color: Colors.secondary }]}>
                {hecho.saldo > 0 ? `${cliente?.nombre} aún debe ${soles(hecho.saldo)}` : `${cliente?.nombre} quedó al día ✓`}
              </Text>
            </View>
          </View>
          <TouchableOpacity style={styles.botonSecundario} onPress={enviarConstancia}>
            <Ionicons name="logo-whatsapp" size={moderateScale(18)} color={Colors.secondary} />
            <Text style={styles.botonSecundarioTexto}>Enviar constancia por WhatsApp</Text>
          </TouchableOpacity>
          <TouchableOpacity style={styles.botonPrincipal} onPress={() => router.back()}>
            <Text style={styles.botonPrincipalTexto}>Listo</Text>
          </TouchableOpacity>
          <TouchableOpacity style={styles.deshacer} onPress={deshacer} disabled={deshaciendo}>
            {deshaciendo ? <ActivityIndicator color={Colors.danger} />
              : <Text style={styles.deshacerTexto}>Me equivoqué, deshacer este cobro</Text>}
          </TouchableOpacity>
        </ScrollView>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      {cabecera}

      {/* QR con el monto, antes de registrar */}
      <Modal visible={!!qr} transparent animationType="fade" onRequestClose={() => setQr(null)}>
        <View style={styles.qrFondo}>
          <View style={styles.qrCard}>
            <Text style={styles.qrTitulo}>Cobrar por {qr?.tipo === 'YAPE' ? 'Yape' : 'Plin'}</Text>
            <Text style={styles.qrMonto}>{qr ? soles(qr.monto) : ''}</Text>
            {qr && (
              <Image source={{ uri: `data:image/png;base64,${qr.tipo === 'YAPE' ? personalizacion.yape_qr_base64 : personalizacion.plin_qr_base64}` }}
                style={styles.qrImagen} resizeMode="contain" />
            )}
            <Text style={styles.qrAyuda}>Que el cliente escanee y pague. Cuando veas que te llegó, registra el cobro.</Text>
            <TouchableOpacity style={styles.botonPrincipal} onPress={() => setQr(null)}>
              <Text style={styles.botonPrincipalTexto}>Listo</Text>
            </TouchableOpacity>
          </View>
        </View>
      </Modal>

      <ScrollView contentContainerStyle={styles.cuerpo} keyboardShouldPersistTaps="handled">
        {/* 1. A quién y cuánto debe */}
        <View style={styles.deudaCard}>
          <Text style={styles.clienteNombre} numberOfLines={1}>{cliente?.nombre}</Text>
          <Text style={styles.deudaEtiqueta}>{deuda > 0 ? 'Debe' : 'No tiene deuda pendiente'}</Text>
          {deuda > 0 && <Text style={styles.deudaMonto}>{soles(deuda)}</Text>}
        </View>

        {deuda > 0 && (
          <>
            {/* 2. Cuánto paga */}
            <Text style={styles.seccion}>¿Cuánto paga?</Text>
            <View style={styles.montoFila}>
              <TouchableOpacity style={[styles.todoBtn, valor === deuda && styles.todoBtnActivo]}
                onPress={() => cambiarMonto(deuda.toFixed(2))}>
                <Text style={[styles.todoTexto, valor === deuda && { color: Colors.white }]}>Todo</Text>
                <Text style={[styles.todoSub, valor === deuda && { color: Colors.white }]}>{soles(deuda)}</Text>
              </TouchableOpacity>
              <View style={[styles.montoCaja, valor > deuda && { borderColor: Colors.danger }]}>
                <Text style={styles.montoPrefijo}>S/</Text>
                <TextInput ref={montoRef} style={styles.montoInput} value={monto} onChangeText={cambiarMonto}
                  placeholder="0.00" placeholderTextColor={Colors.gray400} keyboardType="decimal-pad" maxLength={10} />
              </View>
            </View>
            <Text style={[styles.queda, valor > deuda && { color: Colors.danger }]}>
              {valor <= 0 ? ' ' : valor > deuda ? `No puede pagar más que la deuda (${soles(deuda)})`
                : queda <= 0 ? 'Queda al día ✓' : `Quedará debiendo ${soles(queda)}`}
            </Text>

            <TouchableOpacity style={styles.vozLink} onPress={() => setVerVoz(v => !v)}>
              <Ionicons name="mic-outline" size={moderateScale(15)} color={Colors.primary} />
              <Text style={styles.vozLinkTexto}>{verVoz ? 'Ocultar' : 'Decir el monto por voz'}</Text>
            </TouchableOpacity>
            {verVoz && (
              <View style={styles.vozBox}>
                {interpretando ? <ActivityIndicator color={Colors.primary} />
                  : <BotonVoz onAudioReady={interpretarVoz} onError={(m) => Toast.show({ type: 'error', text1: m })} />}
                <Text style={styles.vozAyuda}>Ej.: «me pagó veinte soles»</Text>
              </View>
            )}

            {/* 3. Cómo paga */}
            {valor > 0 && valor <= deuda && (
              <>
                <Text style={styles.seccion}>¿Cómo paga?</Text>
                <EditorPagos total={valor} valor={pagos} onCambiar={setPagos} sinFiado />
                {conQr.map(q => (
                  <TouchableOpacity key={q.tipo} style={styles.botonQr} onPress={() => setQr(q)}>
                    <Ionicons name="qr-code-outline" size={moderateScale(18)} color={q.tipo === 'YAPE' ? '#7C3AED' : '#0EA5E9'} />
                    <Text style={[styles.botonQrTexto, { color: q.tipo === 'YAPE' ? '#7C3AED' : '#0EA5E9' }]}>
                      Mostrar QR de {q.tipo === 'YAPE' ? 'Yape' : 'Plin'} · {soles(q.monto)}
                    </Text>
                  </TouchableOpacity>
                ))}
              </>
            )}
          </>
        )}
      </ScrollView>

      {/* 4. Un solo botón, que dice lo que va a pasar */}
      {deuda > 0 && (
        <View style={styles.pie}>
          <TouchableOpacity style={[styles.botonPrincipal, (!!problema || guardando) && styles.botonDeshabilitado]}
            onPress={cobrar} disabled={guardando}>
            {guardando ? <ActivityIndicator color={Colors.white} />
              : <Text style={styles.botonPrincipalTexto} numberOfLines={1}>{textoBoton}</Text>}
          </TouchableOpacity>
        </View>
      )}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  headerTitle: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary },
  cuerpo: { padding: Spacing.base, paddingBottom: moderateScale(120), gap: Spacing.sm },
  deudaCard: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.lg, alignItems: 'center', gap: 2 },
  clienteNombre: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  deudaEtiqueta: { fontSize: Typography.sm, color: Colors.textSecondary },
  deudaMonto: { fontSize: Typography['3xl'], fontWeight: Typography.extrabold, color: Colors.danger },
  seccion: { fontSize: Typography.sm, fontWeight: Typography.bold, color: Colors.textPrimary, marginTop: Spacing.md },
  montoFila: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'stretch' },
  todoBtn: { paddingHorizontal: Spacing.md, borderRadius: Radius.md, borderWidth: 1.5, borderColor: Colors.secondary,
             backgroundColor: Colors.white, alignItems: 'center', justifyContent: 'center', minWidth: moderateScale(92) },
  todoBtnActivo: { backgroundColor: Colors.secondary },
  todoTexto: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.secondary },
  todoSub: { fontSize: Typography.xs, color: Colors.secondary },
  montoCaja: { flex: 1, flexDirection: 'row', alignItems: 'center', backgroundColor: Colors.white, borderRadius: Radius.md,
               borderWidth: 1.5, borderColor: Colors.gray200, paddingHorizontal: Spacing.md },
  montoPrefijo: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textSecondary },
  montoInput: { flex: 1, fontSize: Typography['2xl'], fontWeight: Typography.bold, color: Colors.textPrimary, paddingVertical: Spacing.md, marginLeft: 6 },
  queda: { fontSize: Typography.sm, fontWeight: Typography.medium, color: Colors.textSecondary },
  vozLink: { flexDirection: 'row', alignItems: 'center', gap: 6, alignSelf: 'flex-start', paddingVertical: 4 },
  vozLinkTexto: { fontSize: Typography.sm, color: Colors.primary, fontWeight: Typography.medium },
  vozBox: { alignItems: 'center', gap: Spacing.xs, paddingVertical: Spacing.sm },
  vozAyuda: { fontSize: Typography.xs, color: Colors.textSecondary },
  botonQr: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.sm, padding: Spacing.md,
             borderRadius: Radius.md, borderWidth: 1, borderColor: Colors.gray200, backgroundColor: Colors.white, marginTop: Spacing.xs },
  botonQrTexto: { fontSize: Typography.sm, fontWeight: Typography.bold },
  pie: { position: 'absolute', left: 0, right: 0, bottom: 0, padding: Spacing.base, backgroundColor: Colors.background,
         borderTopWidth: 1, borderTopColor: Colors.gray200 },
  botonPrincipal: { backgroundColor: Colors.secondary, borderRadius: Radius.md, paddingVertical: Spacing.md, alignItems: 'center' },
  botonDeshabilitado: { opacity: 0.45 },
  botonPrincipalTexto: { color: Colors.white, fontSize: Typography.base, fontWeight: Typography.bold },
  botonSecundario: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'center', justifyContent: 'center', padding: Spacing.md,
                     borderRadius: Radius.md, borderWidth: 1.5, borderColor: Colors.secondary, backgroundColor: Colors.white },
  botonSecundarioTexto: { color: Colors.secondary, fontWeight: Typography.bold, fontSize: Typography.sm },
  deshacer: { alignItems: 'center', padding: Spacing.md },
  deshacerTexto: { color: Colors.danger, fontSize: Typography.sm, fontWeight: Typography.medium },
  exitoBox: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.lg, alignItems: 'center', gap: 4, marginBottom: Spacing.sm },
  exitoTitulo: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  exitoMonto: { fontSize: Typography['3xl'], fontWeight: Typography.extrabold, color: Colors.secondary },
  exitoDetalle: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center' },
  saldoChip: { marginTop: Spacing.sm, paddingHorizontal: Spacing.md, paddingVertical: 6, borderRadius: Radius.full, backgroundColor: Colors.gray100 },
  saldoChipOk: { backgroundColor: Colors.secondaryLight },
  saldoChipTexto: { fontSize: Typography.sm, fontWeight: Typography.medium, color: Colors.textPrimary },
  qrFondo: { flex: 1, backgroundColor: 'rgba(0,0,0,0.6)', justifyContent: 'center', padding: Spacing.lg },
  qrCard: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.lg, alignItems: 'center', gap: Spacing.sm,
            width: '100%', maxWidth: 400, alignSelf: 'center' },
  qrTitulo: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  qrMonto: { fontSize: Typography['3xl'], fontWeight: Typography.extrabold, color: Colors.textPrimary },
  qrImagen: { width: '80%', maxWidth: moderateScale(240), aspectRatio: 1, height: undefined },
  qrAyuda: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center' },
});
