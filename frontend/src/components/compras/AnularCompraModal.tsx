/**
 * [v2.2] Anular una compra con todo a la vista: qué stock sale, qué deuda se cancela
 * y, si ya estaba pagada (todo o parte), cuánto debe devolver el proveedor o si se
 * descuenta de lo que se le debe por otras compras.
 */
import React, { useEffect, useState } from 'react';
import { View, Text, Modal, TouchableOpacity, StyleSheet, ActivityIndicator, ScrollView, Alert, useWindowDimensions } from 'react-native';
import { Ionicons } from '@expo/vector-icons';

import { comprasApi } from '../../services/api';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { Colors, Typography, Spacing, Radius } from '../../theme';

interface Resumen {
  comprobante: string; total: number; pagado: number; deuda_que_se_anula: number; otra_deuda: number;
  se_puede_descontar: number; productos: { producto_id: string; nombre: string; cantidad: number; stock_actual: number }[];
  bloqueo: string | null;
}

interface Props {
  compraId: string | null;               // null = cerrado
  dinero: (n: number) => string;
  onCerrar: () => void;
  onAnulada: () => void;
}

export const AnularCompraModal: React.FC<Props> = ({ compraId, dinero, onCerrar, onAnulada }) => {
  const [r, setR] = useState<Resumen | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [modo, setModo] = useState<'DEVUELTO' | 'DESCONTAR'>('DEVUELTO');
  const [enviando, setEnviando] = useState(false);
  const { height } = useWindowDimensions();

  useEffect(() => {
    if (!compraId) return;
    setR(null); setError(null); setModo('DEVUELTO');
    comprasApi.vistaAnulacion(compraId)
      .then((x) => setR(x.data))
      .catch((e) => setError(mensajeErrorApi(e, 'No se pudo revisar la compra')));
  }, [compraId]);

  const descuento = r && modo === 'DESCONTAR' ? r.se_puede_descontar : 0;
  const devuelve = r ? Math.round((r.pagado - descuento) * 100) / 100 : 0;

  const anular = async () => {
    if (!compraId || !r) return;
    setEnviando(true);
    try {
      const res = (await comprasApi.anular(compraId, r.pagado > 0 ? modo : undefined)).data || {};
      const partes = [`Se anuló ${r.comprobante}.`];
      if (r.productos.length) partes.push('El stock que trajo ya salió del inventario.');
      if (res.deuda_anulada > 0) partes.push(`Ya no le debes ${dinero(res.deuda_anulada)} por esta compra.`);
      if (res.descontado > 0) partes.push(`Se descontaron ${dinero(res.descontado)} de tus otras compras con este proveedor.`);
      if (res.reembolso > 0) partes.push(`💵 El proveedor debe devolverte ${dinero(res.reembolso)}.`);
      Alert.alert('Compra anulada', partes.join('\n\n'));
      onAnulada();
    } catch (e: any) {
      Alert.alert('No se pudo anular', mensajeErrorApi(e, 'Intenta de nuevo'));
    } finally { setEnviando(false); }
  };

  return (
    <Modal visible={!!compraId} transparent animationType="fade" onRequestClose={onCerrar}>
      <View style={styles.fondo}>
        <View style={styles.hoja}>
          <View style={styles.cabecera}>
            <Text style={styles.titulo}>Anular compra{r ? ` ${r.comprobante}` : ''}</Text>
            <TouchableOpacity onPress={onCerrar}><Ionicons name="close" size={22} color={Colors.textSecondary} /></TouchableOpacity>
          </View>
          {!r && !error && <ActivityIndicator color={Colors.primary} style={{ marginVertical: Spacing.lg }} />}
          {error && <Text style={styles.error}>{error}</Text>}
          {r && (
            <ScrollView style={{ maxHeight: height * 0.6 }}>
              {r.bloqueo ? (
                <Text style={styles.error}>No se puede anular: {r.bloqueo}</Text>
              ) : (
                <>
                  <Text style={styles.subtitulo}>Total de la compra: {dinero(r.total)}</Text>
                  {r.productos.length > 0 && (
                    <View style={styles.bloque}>
                      <Text style={styles.bloqueTitulo}>📦 Sale del inventario</Text>
                      {r.productos.map((p) => (
                        <Text key={p.producto_id} style={styles.texto}>• {p.nombre}: −{p.cantidad.toLocaleString('es-PE')} (queda {(p.stock_actual - p.cantidad).toLocaleString('es-PE')})</Text>
                      ))}
                    </View>
                  )}
                  {r.deuda_que_se_anula > 0 && (
                    <View style={styles.bloque}>
                      <Text style={styles.bloqueTitulo}>🧾 Deuda que se cancela</Text>
                      <Text style={styles.texto}>Ya no le deberás {dinero(r.deuda_que_se_anula)} por esta compra.</Text>
                    </View>
                  )}
                  {r.pagado > 0 && (
                    <View style={[styles.bloque, styles.bloquePago]}>
                      <Text style={styles.bloqueTitulo}>💵 Ya pagaste {dinero(r.pagado)} de esta compra</Text>
                      <Text style={styles.texto}>¿Qué pasa con ese dinero?</Text>
                      <Opcion activa={modo === 'DEVUELTO'} onPress={() => setModo('DEVUELTO')}
                        titulo={`El proveedor me devuelve ${dinero(r.pagado)}`}
                        detalle="Te reembolsa en efectivo, Yape o transferencia." />
                      {r.se_puede_descontar > 0 && (
                        <Opcion activa={modo === 'DESCONTAR'} onPress={() => setModo('DESCONTAR')}
                          titulo="Descontarlo de lo que le debo"
                          detalle={`Le debes ${dinero(r.otra_deuda)} por otras compras: se descuentan ${dinero(r.se_puede_descontar)}`
                            + (r.pagado > r.se_puede_descontar ? ` y te devuelve ${dinero(r.pagado - r.se_puede_descontar)}.` : '.')} />
                      )}
                      {devuelve > 0 && (
                        <View style={styles.reembolso}>
                          <Text style={styles.reembolsoTexto}>El proveedor debe reembolsarte {dinero(devuelve)}</Text>
                        </View>
                      )}
                    </View>
                  )}
                  <Text style={styles.nota}>No se puede deshacer. Después podrás volver a registrar el mismo comprobante si fue un error.</Text>
                </>
              )}
            </ScrollView>
          )}
          <View style={styles.acciones}>
            <TouchableOpacity style={styles.cancelar} onPress={onCerrar}><Text style={styles.cancelarTexto}>Cerrar</Text></TouchableOpacity>
            {r && !r.bloqueo && (
              <TouchableOpacity style={[styles.anular, enviando && { opacity: 0.6 }]} onPress={anular} disabled={enviando}>
                {enviando ? <ActivityIndicator color={Colors.white} /> : <Text style={styles.anularTexto}>Anular compra</Text>}
              </TouchableOpacity>
            )}
          </View>
        </View>
      </View>
    </Modal>
  );
};

const Opcion = ({ activa, onPress, titulo, detalle }: { activa: boolean; onPress: () => void; titulo: string; detalle: string }) => (
  <TouchableOpacity style={[styles.opcion, activa && styles.opcionActiva]} onPress={onPress}>
    <Ionicons name={activa ? 'radio-button-on' : 'radio-button-off'} size={20} color={activa ? Colors.primary : Colors.gray400} />
    <View style={{ flex: 1 }}>
      <Text style={styles.opcionTitulo}>{titulo}</Text>
      <Text style={styles.opcionDetalle}>{detalle}</Text>
    </View>
  </TouchableOpacity>
);

const styles = StyleSheet.create({
  fondo: { flex: 1, backgroundColor: 'rgba(0,0,0,0.45)', justifyContent: 'center', padding: Spacing.md },
  hoja: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.md, width: '100%', maxWidth: 520, alignSelf: 'center' },
  cabecera: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary, flex: 1 },
  subtitulo: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: Spacing.sm },
  bloque: { backgroundColor: Colors.gray100, borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.sm, gap: 2 },
  bloquePago: { backgroundColor: Colors.warningLight },
  bloqueTitulo: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary, marginBottom: 2 },
  texto: { fontSize: Typography.sm, color: Colors.textPrimary },
  opcion: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'flex-start', padding: Spacing.sm, borderRadius: Radius.md,
            borderWidth: 1, borderColor: Colors.gray200, backgroundColor: Colors.white, marginTop: Spacing.sm },
  opcionActiva: { borderColor: Colors.primary },
  opcionTitulo: { fontSize: Typography.sm, fontWeight: '700', color: Colors.textPrimary },
  opcionDetalle: { fontSize: Typography.sm, color: Colors.textSecondary },
  reembolso: { marginTop: Spacing.sm, backgroundColor: Colors.white, borderRadius: Radius.sm, padding: Spacing.sm, borderLeftWidth: 3, borderLeftColor: Colors.warning },
  reembolsoTexto: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary },
  nota: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: 4 },
  error: { fontSize: Typography.sm, color: Colors.danger, marginVertical: Spacing.sm },
  acciones: { flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.md },
  cancelar: { flex: 1, paddingVertical: Spacing.sm + 2, borderRadius: Radius.md, borderWidth: 1, borderColor: Colors.gray200, alignItems: 'center' },
  cancelarTexto: { fontWeight: '700', color: Colors.textPrimary },
  anular: { flex: 1, paddingVertical: Spacing.sm + 2, borderRadius: Radius.md, backgroundColor: Colors.danger, alignItems: 'center' },
  anularTexto: { fontWeight: '700', color: Colors.white },
});
