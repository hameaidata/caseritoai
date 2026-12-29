/**
 * [v2.2] Cómo se pagó una venta. Lo normal es un toque (un método por el total);
 * "Dividir pago" permite hasta 4 partes (ej. Efectivo 30 + Yape 20, o Efectivo 30 +
 * Fiado 20). La parte "Fiado" exige elegir el cliente. Lo usan el carrito, la
 * corrección de pago y la corrección de productos.
 */
import React, { useEffect, useState } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, FlatList, ScrollView,
} from 'react-native';
import { Modal } from '../common/Modal';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { clientesApi } from '../../services/api';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { soloDecimal } from '../../utils/numeros';

export const METODOS_VENTA = [
  { value: 'EFECTIVO', label: 'Efectivo', icon: 'cash-outline', color: '#16A34A' },
  { value: 'YAPE', label: 'Yape', icon: 'qr-code-outline', color: '#7C3AED' },
  { value: 'PLIN', label: 'Plin', icon: 'qr-code-outline', color: '#0EA5E9' },
  { value: 'IZIPAY', label: 'Izipay', icon: 'card-outline', color: '#EA580C' },
  { value: 'TARJETA', label: 'Tarjeta', icon: 'card-outline', color: '#2563EB' },
  { value: 'FIADO', label: 'Fiado', icon: 'person-outline', color: '#A34444' },
] as const;

export interface PagoItem { metodo: string; monto: string }
export interface PagosForm { dividido: boolean; items: PagoItem[] }
export interface ClienteSel { id: string; nombre: string }

export const pagosIniciales = (metodo = 'EFECTIVO'): PagosForm => ({ dividido: false, items: [{ metodo, monto: '' }] });

const num = (t: string) => {
  const n = parseFloat((t || '').replace(',', '.'));
  return Number.isFinite(n) ? n : 0;
};
const r2 = (n: number) => Math.round(n * 100) / 100;

/**
 * [v2.2] Corregir productos de una venta ya cobrada: se conserva lo que el cliente
 * ya pagó y solo se ajusta la diferencia.
 * - Total mayor: se agrega una parte "por cobrar" con la diferencia (Efectivo por
 *   defecto; el vendedor puede cambiar el método).
 * - Total menor: se descuenta de las últimas partes (lo que se devuelve al cliente).
 */
export function ajustarPagos(originales: { metodo: string; monto: number }[], total: number): PagosForm {
  const orig = originales.filter((p) => p.monto > 0).map((p) => ({ metodo: p.metodo === 'MIXTO' ? 'EFECTIVO' : p.metodo, monto: r2(p.monto) }));
  if (!orig.length || total <= 0) return pagosIniciales(orig[0]?.metodo || 'EFECTIVO');
  const pagado = r2(orig.reduce((a, p) => a + p.monto, 0));
  let partes = orig;
  if (total > pagado + 0.009) {
    const nuevo = METODOS_VENTA.find((m) => m.value !== 'FIADO' && !orig.some((p) => p.metodo === m.value))?.value || 'EFECTIVO';
    partes = [...orig, { metodo: nuevo, monto: r2(total - pagado) }];
  } else if (total < pagado - 0.009) {
    let exceso = r2(pagado - total);
    partes = [...orig].reverse().map((p) => {
      const baja = Math.min(p.monto, exceso);
      exceso = r2(exceso - baja);
      return { ...p, monto: r2(p.monto - baja) };
    }).reverse().filter((p) => p.monto > 0);
  }
  if (partes.length === 1) return pagosIniciales(partes[0].metodo);
  return { dividido: true, items: partes.map((p) => ({ metodo: p.metodo, monto: p.monto.toFixed(2) })) };
}

/** Partes a enviar al servidor (un método = el total). */
export function pagosParaEnviar(f: PagosForm, total: number) {
  if (!f.dividido) return [{ metodo: f.items[0].metodo, monto: r2(total) }];
  return f.items.filter((i) => num(i.monto) > 0).map((i) => ({ metodo: i.metodo, monto: r2(num(i.monto)) }));
}

export function errorPagos(f: PagosForm, total: number, cliente: ClienteSel | null): string | null {
  const partes = pagosParaEnviar(f, total);
  if (!partes.length) return 'Indica cómo se pagó';
  const suma = r2(partes.reduce((a, p) => a + p.monto, 0));
  if (Math.abs(suma - r2(total)) > 0.009) return `Los pagos suman S/${suma.toFixed(2)} y la venta es de S/${total.toFixed(2)}`;
  if (partes.some((p) => p.metodo === 'FIADO') && !cliente) return 'Elige el cliente que queda debiendo';
  return null;
}

export const EditorPagos: React.FC<{
  total: number; valor: PagosForm; onCambiar: (f: PagosForm) => void;
  cliente?: ClienteSel | null; onCliente?: (c: ClienteSel | null) => void;
  /** [v2.2] Cobro de una deuda: sin la opción Fiado */
  sinFiado?: boolean;
}> = ({ total, valor, onCambiar, cliente = null, onCliente = () => {}, sinFiado = false }) => {
  const metodos = sinFiado ? METODOS_VENTA.filter((m) => m.value !== 'FIADO') : METODOS_VENTA;
  const [recibido, setRecibido] = useState('');
  const [verClientes, setVerClientes] = useState(false);
  const partes = pagosParaEnviar(valor, total);
  const suma = r2(partes.reduce((a, p) => a + p.monto, 0));
  const falta = r2(total - suma);
  const hayFiado = valor.items.some((i) => i.metodo === 'FIADO');
  useEffect(() => { setRecibido(''); }, [total]);

  const setItem = (idx: number, cambios: Partial<PagoItem>) =>
    onCambiar({ ...valor, items: valor.items.map((it, i) => (i === idx ? { ...it, ...cambios } : it)) });

  const dividir = () => {
    const primero = { ...valor.items[0], monto: valor.items[0].monto || '' };
    const usado = valor.dividido ? valor.items.reduce((a, i) => a + num(i.monto), 0) : 0;
    if (!valor.dividido) {
      onCambiar({ dividido: true, items: [{ ...primero, monto: '' }, { metodo: primero.metodo === 'YAPE' ? 'EFECTIVO' : 'YAPE', monto: '' }] });
      return;
    }
    if (valor.items.length >= 4) return;
    const libre = metodos.find((m) => !valor.items.some((i) => i.metodo === m.value))?.value || 'EFECTIVO';
    onCambiar({ ...valor, items: [...valor.items, { metodo: libre, monto: falta > 0 ? String(r2(total - usado)) : '' }] });
  };

  const quitar = (idx: number) => {
    const items = valor.items.filter((_, i) => i !== idx);
    onCambiar(items.length <= 1 ? { dividido: false, items: [{ metodo: items[0]?.metodo || 'EFECTIVO', monto: '' }] } : { ...valor, items });
  };

  // Al salir de un monto, la última parte vacía se completa con lo que falta
  const completarUltima = () => {
    if (!valor.dividido) return;
    const vacias = valor.items.map((it, i) => (num(it.monto) > 0 ? -1 : i)).filter((i) => i >= 0);
    if (vacias.length !== 1) return;
    const resto = r2(total - valor.items.reduce((a, i) => a + num(i.monto), 0));
    if (resto > 0) setItem(vacias[0], { monto: resto.toFixed(2) });
  };

  const Chips = ({ actual, onElegir }: { actual: string; onElegir: (m: string) => void }) => (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 6 }}>
      {metodos.map((m) => {
        const activo = actual === m.value;
        return (
          <TouchableOpacity key={m.value} onPress={() => onElegir(m.value)}
            style={[styles.chip, activo && { backgroundColor: m.color, borderColor: m.color }]}>
            <Ionicons name={m.icon as any} size={moderateScale(14)} color={activo ? Colors.white : m.color} />
            <Text style={[styles.chipTexto, activo && { color: Colors.white, fontWeight: '700' }]}>{m.label}</Text>
          </TouchableOpacity>
        );
      })}
    </ScrollView>
  );

  const vuelto = !valor.dividido && valor.items[0].metodo === 'EFECTIVO' && num(recibido) > total ? r2(num(recibido) - total) : 0;

  return (
    <View>
      {!valor.dividido ? (
        <>
          <Chips actual={valor.items[0].metodo} onElegir={(m) => onCambiar({ dividido: false, items: [{ metodo: m, monto: '' }] })} />
          {valor.items[0].metodo === 'EFECTIVO' && total > 0 && (
            <View style={styles.vuelto}>
              <Text style={styles.ayuda}>Recibido (opcional)</Text>
              <TextInput style={styles.inputChico} value={recibido} onChangeText={(v) => setRecibido(soloDecimal(v))} keyboardType="decimal-pad"
                placeholder={total.toFixed(2)} placeholderTextColor={Colors.gray400} />
              {vuelto > 0 && <Text style={styles.vueltoTexto}>Vuelto S/{vuelto.toFixed(2)}</Text>}
            </View>
          )}
        </>
      ) : valor.items.map((it, idx) => (
        <View key={idx} style={styles.parte}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginBottom: 6 }}>
            <Text style={styles.parteNum}>{idx + 1}</Text>
            <TextInput style={[styles.inputChico, { flex: 1 }]} value={it.monto} keyboardType="decimal-pad"
              onChangeText={(t) => setItem(idx, { monto: soloDecimal(t) })} onEndEditing={completarUltima}
              placeholder={idx === valor.items.length - 1 && falta > 0 ? falta.toFixed(2) : '0.00'} placeholderTextColor={Colors.gray400} />
            <TouchableOpacity onPress={() => quitar(idx)}><Ionicons name="close-circle" size={22} color={Colors.gray400} /></TouchableOpacity>
          </View>
          <Chips actual={it.metodo} onElegir={(m) => setItem(idx, { metodo: m })} />
        </View>
      ))}

      <View style={styles.pie}>
        {(!valor.dividido || valor.items.length < 4) && (
          <TouchableOpacity onPress={dividir}><Text style={styles.link}>+ Dividir pago</Text></TouchableOpacity>
        )}
        {valor.dividido && (
          <Text style={[styles.estado, { color: Math.abs(falta) < 0.01 ? Colors.secondary : Colors.danger }]}>
            {Math.abs(falta) < 0.01 ? '✓ Pago completo' : falta > 0 ? `Falta S/${falta.toFixed(2)}` : `Sobra S/${(-falta).toFixed(2)}`}
          </Text>
        )}
      </View>

      {hayFiado && (
        <TouchableOpacity style={styles.cliente} onPress={() => setVerClientes(true)}>
          <Ionicons name="person-circle-outline" size={22} color={cliente ? Colors.primary : Colors.danger} />
          <Text style={[styles.clienteTexto, !cliente && { color: Colors.danger }]}>
            {cliente ? `Queda debiendo: ${cliente.nombre}` : 'Elegir quién queda debiendo (obligatorio)'}
          </Text>
          <Ionicons name="chevron-forward" size={16} color={Colors.gray400} />
        </TouchableOpacity>
      )}

      <SelectorCliente visible={verClientes} onCerrar={() => setVerClientes(false)} onElegir={onCliente} />
    </View>
  );
};

const SelectorCliente: React.FC<{ visible: boolean; onCerrar: () => void; onElegir: (c: ClienteSel) => void }> = ({ visible, onCerrar, onElegir }) => {
  const [q, setQ] = useState('');
  const [lista, setLista] = useState<any[]>([]);
  useEffect(() => {
    if (!visible) return;
    const t = setTimeout(async () => {
      try { setLista((await clientesApi.listar(q || undefined)).data); } catch { setLista([]); }
    }, 250);
    return () => clearTimeout(t);
  }, [q, visible]);
  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet" onRequestClose={onCerrar}>
      <SafeAreaView style={{ flex: 1, backgroundColor: Colors.background }} edges={['top']}>
        <View style={styles.modalHeader}>
          <TouchableOpacity onPress={onCerrar}><Ionicons name="close" size={24} color={Colors.textPrimary} /></TouchableOpacity>
          <Text style={styles.modalTitulo}>¿Quién queda debiendo?</Text>
          <View style={{ width: 24 }} />
        </View>
        <TextInput style={[styles.inputChico, { margin: Spacing.md }]} value={q} onChangeText={setQ} placeholder="Buscar cliente"
          placeholderTextColor={Colors.gray400} autoFocus />
        <FlatList data={lista} keyExtractor={(c) => c.id} keyboardShouldPersistTaps="handled"
          ListEmptyComponent={<Text style={[styles.ayuda, { textAlign: 'center', margin: Spacing.lg }]}>Sin resultados. Crea el cliente en la sección Clientes.</Text>}
          renderItem={({ item }) => (
            <TouchableOpacity style={styles.item} onPress={() => { onElegir({ id: item.id, nombre: item.nombre }); onCerrar(); }}>
              <Text style={styles.clienteTexto}>{item.nombre}</Text>
              <Text style={styles.ayuda}>{item.celular || ''}{item.saldo > 0 ? ` · debe S/${Number(item.saldo).toFixed(2)}` : ''}</Text>
            </TouchableOpacity>
          )} />
      </SafeAreaView>
    </Modal>
  );
};

const styles = StyleSheet.create({
  chip: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingVertical: 8, paddingHorizontal: Spacing.md, borderRadius: Radius.full,
          borderWidth: 1, borderColor: Colors.gray200, backgroundColor: Colors.white },
  chipTexto: { fontSize: Typography.sm, color: Colors.textPrimary },
  vuelto: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginTop: Spacing.sm },
  vueltoTexto: { color: Colors.secondary, fontWeight: '700' },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary },
  inputChico: { minWidth: 90, borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md, paddingHorizontal: Spacing.sm,
                paddingVertical: 8, fontSize: Typography.base, color: Colors.textPrimary, backgroundColor: Colors.white },
  parte: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.sm, borderWidth: 1, borderColor: Colors.gray100 },
  parteNum: { width: 22, height: 22, borderRadius: 11, backgroundColor: Colors.gray100, textAlign: 'center', lineHeight: 22, fontSize: Typography.sm },
  pie: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginTop: Spacing.sm },
  link: { color: Colors.primary, fontWeight: '700', fontSize: Typography.sm },
  estado: { fontWeight: '700', fontSize: Typography.sm },
  cliente: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, padding: Spacing.sm, marginTop: Spacing.sm, borderRadius: Radius.md,
             backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.gray200 },
  clienteTexto: { flex: 1, fontSize: Typography.base, fontWeight: '600', color: Colors.textPrimary },
  modalHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: Spacing.md },
  modalTitulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  item: { paddingVertical: Spacing.sm, paddingHorizontal: Spacing.md, borderBottomWidth: 1, borderBottomColor: Colors.gray100 },
});
