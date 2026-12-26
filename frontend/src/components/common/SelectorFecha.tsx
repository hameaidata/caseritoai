/**
 * [v2.2] Campo de fecha con calendario: se toca y se elige el día (no se escribe).
 * Trabaja con fechas ISO "AAAA-MM-DD". Sin dependencias nativas.
 */
import React, { useMemo, useState } from 'react';
import { View, Text, Modal, TouchableOpacity, StyleSheet, Pressable } from 'react-native';
import { Ionicons } from '@expo/vector-icons';

import { Colors, Typography, Spacing, Radius } from '../../theme';

const MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];
const DIAS = ['L', 'M', 'M', 'J', 'V', 'S', 'D'];

const aISO = (y: number, m: number, d: number) => `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
const hoyISO = () => { const f = new Date(); return aISO(f.getFullYear(), f.getMonth(), f.getDate()); };
const valida = (iso?: string | null) => !!iso && /^\d{4}-\d{2}-\d{2}$/.test(iso.slice(0, 10));

/** "2026-12-26" → "sáb 26 dic 2026" */
export function fechaLarga(iso?: string | null): string {
  if (!valida(iso)) return '';
  const [y, m, d] = iso!.slice(0, 10).split('-').map(Number);
  const f = new Date(y, m - 1, d);
  const dia = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'][f.getDay()];
  return `${dia} ${d} ${MESES[m - 1].slice(0, 3).toLowerCase()} ${y}`;
}

interface Props {
  etiqueta?: string;
  valor: string | null | undefined;          // ISO o vacío
  onCambiar: (iso: string | null) => void;
  placeholder?: string;
  opcional?: boolean;                        // muestra "Quitar fecha"
  minimo?: string | null;                    // ISO
  maximo?: string | null;                    // ISO
  ayuda?: string;
  ancho?: number;
  atajos?: { texto: string; dias: number }[]; // p. ej. "+15 días" desde hoy
}

export const SelectorFecha: React.FC<Props> = ({ etiqueta, valor, onCambiar, placeholder = 'Elegir fecha', opcional,
  minimo, maximo, ayuda, ancho, atajos }) => {
  const [abierto, setAbierto] = useState(false);
  const base = valida(valor) ? valor!.slice(0, 10) : hoyISO();
  const [vista, setVista] = useState<{ y: number; m: number }>({ y: Number(base.slice(0, 4)), m: Number(base.slice(5, 7)) - 1 });

  const abrir = () => {
    const b = valida(valor) ? valor!.slice(0, 10) : hoyISO();
    setVista({ y: Number(b.slice(0, 4)), m: Number(b.slice(5, 7)) - 1 });
    setAbierto(true);
  };

  const celdas = useMemo(() => {
    const primero = new Date(vista.y, vista.m, 1).getDay();      // 0 = domingo
    const vacias = (primero + 6) % 7;                             // la semana empieza el lunes
    const total = new Date(vista.y, vista.m + 1, 0).getDate();
    return [...Array(vacias).fill(null), ...Array.from({ length: total }, (_, i) => i + 1)];
  }, [vista]);

  const fuera = (iso: string) => (!!minimo && iso < minimo.slice(0, 10)) || (!!maximo && iso > maximo.slice(0, 10));
  const mover = (delta: number) => setVista((v) => {
    const m = v.m + delta;
    return { y: v.y + Math.floor(m / 12), m: ((m % 12) + 12) % 12 };
  });
  const elegir = (iso: string) => { if (!fuera(iso)) { onCambiar(iso); setAbierto(false); } };
  const masDias = (n: number) => { const f = new Date(); f.setDate(f.getDate() + n); return aISO(f.getFullYear(), f.getMonth(), f.getDate()); };
  const hoy = hoyISO();
  const elegido = valida(valor) ? valor!.slice(0, 10) : null;

  return (
    <View style={[{ marginBottom: Spacing.sm }, ancho ? { flex: ancho } : null]}>
      {etiqueta ? <Text style={styles.label}>{etiqueta}</Text> : null}
      <TouchableOpacity style={styles.campo} onPress={abrir} activeOpacity={0.7}>
        <Ionicons name="calendar-outline" size={18} color={Colors.primary} />
        <Text style={[styles.valor, !elegido && { color: Colors.gray400 }]} numberOfLines={1}>{elegido ? fechaLarga(elegido) : placeholder}</Text>
      </TouchableOpacity>
      {ayuda ? <Text style={styles.ayuda}>{ayuda}</Text> : null}

      <Modal visible={abierto} transparent animationType="fade" onRequestClose={() => setAbierto(false)}>
        <Pressable style={styles.fondo} onPress={() => setAbierto(false)}>
          <Pressable style={styles.hoja} onPress={() => {}}>
            {etiqueta ? <Text style={styles.tituloHoja}>{etiqueta}</Text> : null}
            <View style={styles.cabecera}>
              <TouchableOpacity onPress={() => mover(-1)} style={styles.flecha}><Ionicons name="chevron-back" size={22} color={Colors.textPrimary} /></TouchableOpacity>
              <Text style={styles.mes}>{MESES[vista.m]} {vista.y}</Text>
              <TouchableOpacity onPress={() => mover(1)} style={styles.flecha}><Ionicons name="chevron-forward" size={22} color={Colors.textPrimary} /></TouchableOpacity>
            </View>
            <View style={styles.semana}>{DIAS.map((d, i) => <Text key={i} style={styles.diaSemana}>{d}</Text>)}</View>
            <View style={styles.grilla}>
              {celdas.map((d, i) => {
                if (d === null) return <View key={`v${i}`} style={styles.celda} />;
                const iso = aISO(vista.y, vista.m, d);
                const sel = iso === elegido;
                const off = fuera(iso);
                return (
                  <TouchableOpacity key={iso} style={styles.celda} disabled={off} onPress={() => elegir(iso)}>
                    <View style={[styles.dia, sel && styles.diaSel, !sel && iso === hoy && styles.diaHoy]}>
                      <Text style={[styles.diaTexto, sel && { color: Colors.white, fontWeight: '700' }, off && { color: Colors.gray200 }]}>{d}</Text>
                    </View>
                  </TouchableOpacity>
                );
              })}
            </View>
            <View style={styles.acciones}>
              {!fuera(hoy) && <TouchableOpacity style={styles.chip} onPress={() => elegir(hoy)}><Text style={styles.chipTexto}>Hoy</Text></TouchableOpacity>}
              {(atajos || []).map((a) => {
                const iso = masDias(a.dias);
                return fuera(iso) ? null : (
                  <TouchableOpacity key={a.texto} style={styles.chip} onPress={() => elegir(iso)}><Text style={styles.chipTexto}>{a.texto}</Text></TouchableOpacity>
                );
              })}
              {opcional && elegido && (
                <TouchableOpacity style={styles.chip} onPress={() => { onCambiar(null); setAbierto(false); }}>
                  <Text style={[styles.chipTexto, { color: Colors.danger }]}>Quitar fecha</Text>
                </TouchableOpacity>
              )}
            </View>
          </Pressable>
        </Pressable>
      </Modal>
    </View>
  );
};

const styles = StyleSheet.create({
  label: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: 4 },
  campo: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md,
           paddingHorizontal: Spacing.sm, paddingVertical: 11, backgroundColor: Colors.white },
  valor: { flex: 1, fontSize: Typography.base, color: Colors.textPrimary },
  ayuda: { fontSize: 12, color: Colors.textSecondary, marginTop: 2 },
  fondo: { flex: 1, backgroundColor: 'rgba(0,0,0,0.45)', justifyContent: 'center', padding: Spacing.md },
  hoja: { backgroundColor: Colors.white, borderRadius: Radius.lg ?? Radius.md, padding: Spacing.md },
  tituloHoja: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary, marginBottom: Spacing.sm, textAlign: 'center' },
  cabecera: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: Spacing.sm },
  flecha: { padding: 6 },
  mes: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  semana: { flexDirection: 'row' },
  diaSemana: { width: `${100 / 7}%`, textAlign: 'center', fontSize: Typography.sm, color: Colors.textSecondary, fontWeight: '600', paddingVertical: 4 },
  grilla: { flexDirection: 'row', flexWrap: 'wrap' },
  celda: { width: `${100 / 7}%`, aspectRatio: 1, alignItems: 'center', justifyContent: 'center' },
  dia: { width: '82%', aspectRatio: 1, borderRadius: 999, alignItems: 'center', justifyContent: 'center' },
  diaSel: { backgroundColor: Colors.primary },
  diaHoy: { borderWidth: 1, borderColor: Colors.primary },
  diaTexto: { fontSize: Typography.base, color: Colors.textPrimary },
  acciones: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm, marginTop: Spacing.sm, justifyContent: 'center' },
  chip: { borderWidth: 1, borderColor: Colors.gray200, borderRadius: 999, paddingHorizontal: Spacing.md, paddingVertical: 6 },
  chipTexto: { fontSize: Typography.sm, fontWeight: '700', color: Colors.primary },
});
