/**
 * [v2.2] Paso obligatorio antes de guardar una compra: por cada producto que
 * entra al inventario se pregunta si se conserva el precio de venta o se cambia.
 * El precio elegido se aplica al producto (y con él a ventas, fiados y kárdex).
 */
import React, { useEffect, useState } from 'react';
import { View, Text, Modal, ScrollView, TouchableOpacity, TextInput, StyleSheet } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';

import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { margen, precioSugerido } from '../../utils/preciosCompra';
import { soloDecimal } from '../../utils/numeros';

export interface ItemPrecio {
  key: string;
  nombre: string;
  nuevo: boolean;                 // producto que se crea con esta compra
  costoUnidad: number;            // costo nuevo por unidad de venta (moneda local)
  costoAnterior: number | null;
  precioActual: number | null;    // null = sin precio (bloqueado)
  precioEscrito: number | null;   // si ya lo escribió antes (p. ej. desde el documento)
}

/** Lo elegido: número = poner ese precio · null = conservar el actual (o dejar bloqueado si no tiene). */
export type DecisionesPrecio = Record<string, number | null>;

interface Props {
  visible: boolean;
  items: ItemPrecio[];
  dinero: (n: number) => string;
  onCancelar: () => void;
  onConfirmar: (d: DecisionesPrecio) => void;
}

type Modo = 'CONSERVAR' | 'CAMBIAR';

export const RevisionPrecios: React.FC<Props> = ({ visible, items, dinero, onCancelar, onConfirmar }) => {
  const [modo, setModo] = useState<Record<string, Modo>>({});
  const [valor, setValor] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!visible) return;
    const m: Record<string, Modo> = {}, v: Record<string, string> = {};
    for (const it of items) {
      const sug = precioSugerido(it.costoUnidad, it.precioActual, it.costoAnterior);
      const sinPrecio = !it.precioActual;
      const perdida = !!it.precioActual && it.costoUnidad >= it.precioActual;
      m[it.key] = it.precioEscrito || sinPrecio || perdida ? 'CAMBIAR' : 'CONSERVAR';
      v[it.key] = String(it.precioEscrito ?? (perdida || sinPrecio ? sug ?? '' : it.precioActual ?? sug ?? ''));
    }
    setModo(m); setValor(v);
  }, [visible]);

  const num = (k: string) => { const n = parseFloat((valor[k] || '').replace(',', '.')); return n > 0 ? n : null; };
  const ajustar = (k: string, delta: number) =>
    setValor((v) => ({ ...v, [k]: String(Math.max(0.1, Math.round(((num(k) || 0) + delta) * 10) / 10)) }));

  const faltan = items.filter((it) => modo[it.key] === 'CAMBIAR' && !num(it.key));
  const confirmar = () => {
    const d: DecisionesPrecio = {};
    for (const it of items) d[it.key] = modo[it.key] === 'CAMBIAR' ? num(it.key) : null;
    onConfirmar(d);
  };

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onCancelar}>
      <SafeAreaView style={styles.safe}>
        <View style={styles.header}>
          <TouchableOpacity onPress={onCancelar}><Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} /></TouchableOpacity>
          <Text style={styles.titulo}>Precios de venta</Text>
          <View style={{ width: moderateScale(22) }} />
        </View>
        <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
          <Text style={styles.intro}>
            Antes de guardar, decide el precio de venta de cada producto. Si lo cambias, el nuevo precio se usa desde ya en ventas y fiados.
          </Text>
          {items.map((it) => {
            const m = modo[it.key];
            const precio = m === 'CAMBIAR' ? num(it.key) : it.precioActual;
            const mg = margen(precio, it.costoUnidad);
            const perdida = precio !== null && precio !== undefined && precio > 0 && it.costoUnidad >= precio;
            const subio = it.costoAnterior && it.costoUnidad > it.costoAnterior * 1.005;
            const bajo = it.costoAnterior && it.costoUnidad < it.costoAnterior * 0.995;
            const sug = precioSugerido(it.costoUnidad, it.precioActual, it.costoAnterior);
            return (
              <View key={it.key} style={[styles.card, perdida && { borderColor: Colors.danger }]}>
                <Text style={styles.nombre}>{it.nombre}{it.nuevo ? '  · nuevo' : ''}</Text>
                <Text style={styles.dato}>
                  Costo por unidad: <Text style={styles.fuerte}>{dinero(it.costoUnidad)}</Text>
                  {it.costoAnterior ? ` (antes ${dinero(it.costoAnterior)}${subio ? ' ▲ subió' : bajo ? ' ▼ bajó' : ''})` : ''}
                </Text>
                <Text style={styles.dato}>Precio de venta actual: <Text style={styles.fuerte}>{it.precioActual ? dinero(it.precioActual) : 'sin precio'}</Text></Text>

                <View style={styles.opciones}>
                  <TouchableOpacity style={[styles.opcion, m === 'CONSERVAR' && styles.opcionActiva]}
                    onPress={() => setModo((x) => ({ ...x, [it.key]: 'CONSERVAR' }))}>
                    <Text style={[styles.opcionTexto, m === 'CONSERVAR' && styles.opcionTextoActiva]}>
                      {it.precioActual ? `Conservar ${dinero(it.precioActual)}` : 'Dejar sin precio (bloqueado)'}
                    </Text>
                  </TouchableOpacity>
                  <TouchableOpacity style={[styles.opcion, m === 'CAMBIAR' && styles.opcionActiva]}
                    onPress={() => setModo((x) => ({ ...x, [it.key]: 'CAMBIAR' }))}>
                    <Text style={[styles.opcionTexto, m === 'CAMBIAR' && styles.opcionTextoActiva]}>{it.precioActual ? 'Cambiar precio' : 'Poner precio'}</Text>
                  </TouchableOpacity>
                </View>

                {m === 'CAMBIAR' && (
                  <View>
                    <View style={styles.filaPrecio}>
                      <TouchableOpacity style={styles.paso} onPress={() => ajustar(it.key, -0.1)}><Text style={styles.pasoTexto}>−</Text></TouchableOpacity>
                      <TextInput style={styles.input} value={valor[it.key] || ''} keyboardType="decimal-pad" placeholder="0.00"
                        placeholderTextColor={Colors.gray400} onChangeText={(t) => setValor((v) => ({ ...v, [it.key]: soloDecimal(t) }))} />
                      <TouchableOpacity style={styles.paso} onPress={() => ajustar(it.key, 0.1)}><Text style={styles.pasoTexto}>+</Text></TouchableOpacity>
                    </View>
                    {sug ? (
                      <TouchableOpacity onPress={() => setValor((v) => ({ ...v, [it.key]: String(sug) }))}>
                        <Text style={styles.link}>Usar sugerido {dinero(sug)}{it.precioActual && it.costoAnterior ? ' (mantiene tu ganancia)' : ' (25 % sobre el costo)'}</Text>
                      </TouchableOpacity>
                    ) : null}
                  </View>
                )}
                {mg !== null && (
                  <Text style={[styles.margen, perdida ? { color: Colors.danger } : mg < 10 ? { color: Colors.warning } : null]}>
                    {perdida ? '⚠ Venderías a pérdida' : `Ganas ${dinero((precio || 0) - it.costoUnidad)} por unidad (${mg} %)`}
                  </Text>
                )}
                {!it.precioActual && m === 'CONSERVAR' && (
                  <Text style={[styles.margen, { color: Colors.warning }]}>🔒 No se podrá vender hasta ponerle precio.</Text>
                )}
              </View>
            );
          })}
        </ScrollView>
        <View style={styles.pie}>
          {faltan.length > 0 && <Text style={[styles.dato, { color: Colors.danger, textAlign: 'center' }]}>Escribe el precio de {faltan[0].nombre}</Text>}
          <TouchableOpacity style={[styles.guardar, faltan.length > 0 && { opacity: 0.5 }]} disabled={faltan.length > 0} onPress={confirmar}>
            <Text style={styles.guardarTexto}>Confirmar y guardar compra</Text>
          </TouchableOpacity>
        </View>
      </SafeAreaView>
    </Modal>
  );
};

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl },
  intro: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: Spacing.md, lineHeight: 20 },
  card: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.md, marginBottom: Spacing.sm, borderWidth: 1, borderColor: Colors.gray200 },
  nombre: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary, marginBottom: 4 },
  dato: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: 2 },
  fuerte: { fontWeight: '700', color: Colors.textPrimary },
  opciones: { flexDirection: 'row', gap: Spacing.sm, marginVertical: Spacing.sm },
  opcion: { flex: 1, borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md, paddingVertical: 10, paddingHorizontal: 6, alignItems: 'center' },
  opcionActiva: { borderColor: Colors.primary, backgroundColor: Colors.primary },
  opcionTexto: { fontSize: Typography.sm, fontWeight: '700', color: Colors.textPrimary, textAlign: 'center' },
  opcionTextoActiva: { color: Colors.white },
  filaPrecio: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginBottom: 6 },
  paso: { width: 44, height: 44, borderRadius: 22, backgroundColor: Colors.gray100, alignItems: 'center', justifyContent: 'center' },
  pasoTexto: { fontSize: 22, fontWeight: '700', color: Colors.textPrimary },
  input: { flex: 1, borderWidth: 1, borderColor: Colors.primary, borderRadius: Radius.md, paddingVertical: 10, textAlign: 'center',
           fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary, backgroundColor: Colors.white },
  link: { color: Colors.primary, fontWeight: '700', fontSize: Typography.sm, marginBottom: 4 },
  margen: { fontSize: Typography.sm, fontWeight: '600', color: Colors.primaryDark, marginTop: 4 },
  pie: { padding: Spacing.md, borderTopWidth: 1, borderTopColor: Colors.gray100, gap: 6 },
  guardar: { backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.md, alignItems: 'center' },
  guardarTexto: { color: Colors.white, fontWeight: '700', fontSize: Typography.base },
});
