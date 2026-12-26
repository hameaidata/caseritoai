/**
 * [v2.2] Prueba gratuita: muestra los días que quedan, los minutos de voz de la prueba
 * y el premio de días extra por usar la app (cargar inventario + registrar ventas).
 * Se oculta si el negocio no está en prueba.
 */
import React, { useCallback, useState } from 'react';
import { View, Text, StyleSheet, TouchableOpacity } from 'react-native';
import { useFocusEffect, useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';

import { suscripcionApi } from '../../services/api';
import { Colors, Typography, Spacing, Radius } from '../../theme';

interface Premio { dias: number; aplicado: boolean; disponible: boolean; ventas: number; ventas_meta: number;
  productos: number; productos_meta: number; cumple: boolean }
interface Estado { estado: string; dias_trial_restantes: number; trial_fin?: string | null; premio?: Premio | null;
  voz_prueba?: { incluidos: number; usados: number; ilimitada: boolean; agotado: boolean } | null }

const Barra = ({ valor, meta }: { valor: number; meta: number }) => (
  <View style={styles.barra}>
    <View style={[styles.relleno, { width: `${Math.min(100, meta > 0 ? (valor / meta) * 100 : 100)}%` },
      valor >= meta && { backgroundColor: Colors.primaryDark }]} />
  </View>
);

export const PremioPrueba: React.FC<{ compacto?: boolean }> = ({ compacto }) => {
  const router = useRouter();
  const [e, setE] = useState<Estado | null>(null);
  useFocusEffect(useCallback(() => {
    suscripcionApi.estado().then((r) => setE(r.data)).catch(() => {});
  }, []));
  if (!e || e.estado !== 'TRIAL') return null;
  const p = e.premio;
  const v = e.voz_prueba;
  const fin = e.trial_fin ? e.trial_fin.slice(8, 10) + '/' + e.trial_fin.slice(5, 7) : null;

  return (
    <TouchableOpacity style={styles.caja} activeOpacity={compacto ? 0.8 : 1} disabled={!compacto}
      onPress={() => router.push('/suscripcion')}>
      <View style={styles.fila}>
        <Ionicons name="time-outline" size={18} color={Colors.primary} />
        <Text style={styles.titulo}>
          Prueba gratuita: {e.dias_trial_restantes} día{e.dias_trial_restantes === 1 ? '' : 's'} más{fin ? ` (hasta el ${fin})` : ''}
        </Text>
        {compacto && <Ionicons name="chevron-forward" size={16} color={Colors.textSecondary} />}
      </View>
      {v && !v.ilimitada && v.incluidos > 0 && (
        <Text style={[styles.texto, v.agotado && { color: Colors.danger }]}>
          🎤 Voz: {Math.max(0, Math.round((v.incluidos - v.usados) * 10) / 10)} de {v.incluidos} min disponibles
          {v.agotado ? ' · se agotaron, puedes seguir registrando a mano' : ''}
        </Text>
      )}
      {p?.disponible && (p.aplicado ? (
        <Text style={[styles.texto, styles.ganado]}>🎉 ¡Ganaste {p.dias} días más de prueba por usar CaseritoAI!</Text>
      ) : (
        <View style={{ marginTop: 6 }}>
          <Text style={styles.subtitulo}>🎁 Gana {p.dias} días más gratis</Text>
          <Text style={styles.texto}>Carga tu inventario: {Math.min(p.productos, p.productos_meta)}/{p.productos_meta} productos</Text>
          <Barra valor={p.productos} meta={p.productos_meta} />
          <Text style={styles.texto}>Registra ventas: {Math.min(p.ventas, p.ventas_meta)}/{p.ventas_meta}</Text>
          <Barra valor={p.ventas} meta={p.ventas_meta} />
        </View>
      ))}
    </TouchableOpacity>
  );
};

const styles = StyleSheet.create({
  caja: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.md, borderWidth: 1,
          borderColor: Colors.primaryLight, marginBottom: Spacing.md },
  fila: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  titulo: { flex: 1, flexShrink: 1, fontSize: Typography.sm, fontWeight: '700', color: Colors.textPrimary },
  subtitulo: { fontSize: Typography.sm, fontWeight: '700', color: Colors.textPrimary, marginBottom: 2 },
  texto: { fontSize: 12, color: Colors.textSecondary, marginTop: 4 },
  ganado: { color: Colors.primary, fontWeight: '700' },
  barra: { height: 6, borderRadius: 3, backgroundColor: Colors.gray200, overflow: 'hidden', marginTop: 3 },
  relleno: { height: 6, backgroundColor: Colors.primary },
});
