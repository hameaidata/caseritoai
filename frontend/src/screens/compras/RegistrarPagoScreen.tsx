/** [v2.2] Registrar un pago a un proveedor: automático (a lo más antiguo) o a un comprobante. */
import React, { useEffect, useState } from 'react';
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, TextInput, Alert, ActivityIndicator } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { comprasApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { Chips } from '../../components/compras/Chips';
import { useCatalogos } from '../../components/compras/useCatalogos';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { ESTADO_COMPRA, aNumero, dinero, fechaAISO, hoyISO, isoAFecha, nombreMedio, textoVencimiento } from '../../utils/compras';
import type { Compra } from '../../types/compras';
import { soloDecimal } from '../../utils/numeros';
import { SelectorFecha } from '../../components/common/SelectorFecha';
import { Ayuda } from '../../components/common/Ayuda';

export default function RegistrarPagoScreen() {
  const router = useRouter();
  const { proveedorId, proveedorNombre, compraId } = useLocalSearchParams<{ proveedorId: string; proveedorNombre?: string; compraId?: string }>();
  const { usuario } = useAuthStore();
  const cat = useCatalogos(usuario?.negocio_id);
  const [pendientes, setPendientes] = useState<Compra[] | null>(null);
  const [destino, setDestino] = useState<string | null>(compraId || null);
  const [monto, setMonto] = useState('');
  const [fecha, setFecha] = useState(isoAFecha(hoyISO()));
  const [medio, setMedio] = useState('EFECTIVO');
  const [operacion, setOperacion] = useState('');
  const [nota, setNota] = useState('');
  const [guardando, setGuardando] = useState(false);

  useEffect(() => {
    comprasApi.listar({ proveedor_id: proveedorId, estado: 'POR_PAGAR', limite: 200 })
      .then((r) => {
        const lista: Compra[] = r.data;
        lista.sort((a, b) => (a.fecha_vencimiento || '9999').localeCompare(b.fecha_vencimiento || '9999') || (a.fecha_emision || '').localeCompare(b.fecha_emision || ''));
        setPendientes(lista);
        const elegido = lista.find((x) => x.id === compraId);
        if (elegido) setMonto(String(elegido.saldo));
      })
      .catch(() => setPendientes([]));
  }, [proveedorId]);

  const deuda = (pendientes || []).reduce((a, c) => a + c.saldo, 0);
  const elegido = pendientes?.find((c) => c.id === destino);

  const guardar = async () => {
    const m = aNumero(monto);
    if (!m || m <= 0) return Alert.alert('Monto', 'Escribe cuánto pagaste.');
    const f = fechaAISO(fecha);
    if (!f) return Alert.alert('Fecha', 'Escríbela como día/mes/año.');
    setGuardando(true);
    try {
      const r = await comprasApi.registrarPago({
        proveedor_id: proveedorId, monto: m, fecha: f, medio_pago: medio, numero_operacion: operacion.trim() || undefined,
        compra_id: destino || undefined, descripcion: nota.trim() || undefined,
      });
      const aplicado = r.data.aplicaciones.map((a: any) => `${a.comprobante}: ${dinero(a.monto, cat)}`).join('\n');
      Toast.show({ type: 'success', text1: 'Pago registrado', text2: `Ahora le debes ${dinero(r.data.saldo_proveedor, cat)}` });
      if (aplicado) Alert.alert('Pago aplicado a', aplicado);
      router.back();
    } catch (e: any) {
      Alert.alert('No se pudo registrar', mensajeErrorApi(e, 'Intenta de nuevo'));
    } finally { setGuardando(false); }
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}><Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} /></TouchableOpacity>
        <View style={{ flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center' }}><Text style={[styles.titulo, { flex: 0, flexShrink: 1 }]} numberOfLines={1}>Pago a {proveedorNombre || 'proveedor'}</Text><Ayuda id="pagoProveedor" /></View>
        <View style={{ width: moderateScale(22) }} />
      </View>
      <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
        <View style={styles.resumen}>
          <Text style={styles.ayuda}>Deuda en comprobantes</Text>
          <Text style={styles.deuda}>{dinero(deuda, cat)}</Text>
        </View>

        <Text style={styles.label}>Monto pagado</Text>
        <TextInput style={styles.input} value={monto} onChangeText={(v) => setMonto(soloDecimal(v))} keyboardType="decimal-pad" placeholder="0.00" placeholderTextColor={Colors.gray400} />
        {deuda > 0 && <TouchableOpacity onPress={() => setMonto(String(elegido ? elegido.saldo : Math.round(deuda * 100) / 100))}><Text style={styles.link}>Pagar todo ({dinero(elegido ? elegido.saldo : deuda, cat)})</Text></TouchableOpacity>}

        <SelectorFecha etiqueta="Fecha del pago" valor={fechaAISO(fecha)} onCambiar={(iso) => setFecha(isoAFecha(iso))} maximo={hoyISO()} />

        <Text style={styles.label}>Medio de pago</Text>
        <Chips scroll opciones={[...(cat?.medios_pago || ['EFECTIVO']), 'NOTA_CREDITO'].map((m) => ({ valor: m, texto: nombreMedio(m) }))} valor={medio} onCambiar={setMedio} />
        {medio !== 'EFECTIVO' && (
          <>
            <Text style={styles.label}>{medio === 'NOTA_CREDITO' ? 'Número de la nota de crédito' : 'N° de operación (opcional)'}</Text>
            <TextInput style={styles.input} value={operacion} onChangeText={setOperacion} placeholderTextColor={Colors.gray400} />
          </>
        )}

        <Text style={styles.label}>¿A qué comprobante?</Text>
        <TouchableOpacity style={[styles.opcion, !destino && styles.opcionActiva]} onPress={() => setDestino(null)}>
          <Ionicons name={!destino ? 'radio-button-on' : 'radio-button-off'} size={18} color={Colors.primary} />
          <View style={{ flex: 1 }}>
            <Text style={styles.opcionTitulo}>Automático</Text>
            <Text style={styles.ayuda}>Primero a lo que vence antes</Text>
          </View>
        </TouchableOpacity>
        {pendientes === null && <ActivityIndicator color={Colors.primary} />}
        {pendientes?.map((c) => {
          const est = ESTADO_COMPRA[c.estado];
          return (
            <TouchableOpacity key={c.id} style={[styles.opcion, destino === c.id && styles.opcionActiva]} onPress={() => setDestino(c.id)}>
              <Ionicons name={destino === c.id ? 'radio-button-on' : 'radio-button-off'} size={18} color={Colors.primary} />
              <View style={{ flex: 1 }}>
                <Text style={styles.opcionTitulo}>{c.comprobante} · {isoAFecha(c.fecha_emision)}</Text>
                <Text style={[styles.ayuda, { color: est.color }]}>{est.texto} · {textoVencimiento(c.dias_para_vencer)}</Text>
              </View>
              <Text style={styles.opcionMonto}>{dinero(c.saldo, cat)}</Text>
            </TouchableOpacity>
          );
        })}

        <Text style={styles.label}>Nota (opcional)</Text>
        <TextInput style={styles.input} value={nota} onChangeText={setNota} placeholderTextColor={Colors.gray400} />

        <TouchableOpacity style={[styles.guardar, guardando && { opacity: 0.6 }]} onPress={guardar} disabled={guardando}>
          {guardando ? <ActivityIndicator color={Colors.white} /> : <Text style={styles.guardarTexto}>Registrar pago</Text>}
        </TouchableOpacity>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary, flex: 1, textAlign: 'center' },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl * 2 },
  resumen: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, alignItems: 'center' },
  deuda: { fontSize: Typography.xl, fontWeight: '700', color: Colors.danger },
  label: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: Spacing.md, marginBottom: 4 },
  input: { borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md, paddingHorizontal: Spacing.sm, paddingVertical: 10,
           fontSize: Typography.base, color: Colors.textPrimary, backgroundColor: Colors.white },
  link: { color: Colors.primary, fontWeight: '700', marginTop: Spacing.xs, fontSize: Typography.sm },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary },
  opcion: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, backgroundColor: Colors.white, padding: Spacing.sm,
            borderRadius: Radius.md, borderWidth: 1, borderColor: Colors.gray100, marginBottom: Spacing.xs },
  opcionActiva: { borderColor: Colors.primary },
  opcionTitulo: { fontSize: Typography.base, fontWeight: '600', color: Colors.textPrimary },
  opcionMonto: { fontWeight: '700', color: Colors.textPrimary },
  guardar: { backgroundColor: Colors.secondary, borderRadius: Radius.md, paddingVertical: Spacing.md, alignItems: 'center', marginTop: Spacing.lg },
  guardarTexto: { color: Colors.white, fontWeight: '700', fontSize: Typography.base },
});
