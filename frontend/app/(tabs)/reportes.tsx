import React, { useState } from 'react';
import {
  View, Text, StyleSheet, TouchableOpacity, ActivityIndicator,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import * as FileSystem from 'expo-file-system';
import * as Sharing from 'expo-sharing';
import Toast from 'react-native-toast-message';

import { reportesApi } from '../../src/services/api';
import { Card } from '../../src/components/common/Card';
import { Button } from '../../src/components/common/Button';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../src/theme';

type Periodo = 'hoy' | 'semana' | 'mes';
type Formato = 'pdf' | 'excel';

export default function ReportesScreen() {
  const [periodo, setPeriodo] = useState<Periodo>('mes');
  const [loading, setLoading] = useState(false);

  const descargar = async (formato: Formato) => {
    setLoading(true);
    try {
      const res = await reportesApi.general(periodo, formato);
      const ext = formato === 'pdf' ? 'pdf' : 'xlsx';
      const fileName = `reporte_${periodo}_${Date.now()}.${ext}`;
      const path = `${FileSystem.documentDirectory}${fileName}`;

      // Blob a base64
      const reader = new FileReader();
      reader.readAsDataURL(res.data);
      reader.onloadend = async () => {
        const base64 = (reader.result as string).split(',')[1];
        await FileSystem.writeAsStringAsync(path, base64, { encoding: FileSystem.EncodingType.Base64 });
        await Sharing.shareAsync(path);
      };
    } catch {
      Toast.show({ type: 'error', text1: 'Error al generar reporte' });
    } finally {
      setLoading(false);
    }
  };

  const periodos: { key: Periodo; label: string; icon: string }[] = [
    { key: 'hoy', label: 'Hoy', icon: 'today-outline' },
    { key: 'semana', label: 'Esta semana', icon: 'calendar-outline' },
    { key: 'mes', label: 'Este mes', icon: 'calendar-number-outline' },
  ];

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <Text style={styles.title}>Reportes</Text>
      </View>

      <View style={styles.scroll}>
        {/* Selector período */}
        <Text style={styles.sectionLabel}>Período</Text>
        <View style={styles.periodoRow}>
          {periodos.map((p) => (
            <TouchableOpacity
              key={p.key}
              style={[styles.periodoBtn, periodo === p.key && styles.periodoBtnActive]}
              onPress={() => setPeriodo(p.key)}
            >
              <Ionicons
                name={p.icon as any}
                size={moderateScale(18)}
                color={periodo === p.key ? Colors.white : Colors.textSecondary}
              />
              <Text style={[styles.periodoLabel, periodo === p.key && styles.periodoLabelActive]}>
                {p.label}
              </Text>
            </TouchableOpacity>
          ))}
        </View>

        {/* Descargar */}
        <Card style={styles.descargaCard}>
          <Text style={styles.descargaTitle}>Reporte General</Text>
          <Text style={styles.descargaSub}>
            Resumen de clientes, deudas y proveedores del período seleccionado
          </Text>

          {loading ? (
            <ActivityIndicator color={Colors.primary} style={{ marginTop: Spacing.base }} />
          ) : (
            <View style={styles.btnsRow}>
              <TouchableOpacity style={[styles.formatBtn, { backgroundColor: Colors.dangerLight }]} onPress={() => descargar('pdf')}>
                <Ionicons name="document-text" size={moderateScale(24)} color={Colors.danger} />
                <Text style={[styles.formatLabel, { color: Colors.danger }]}>PDF</Text>
              </TouchableOpacity>

              <TouchableOpacity style={[styles.formatBtn, { backgroundColor: Colors.secondaryLight }]} onPress={() => descargar('excel')}>
                <Ionicons name="grid" size={moderateScale(24)} color={Colors.secondary} />
                <Text style={[styles.formatLabel, { color: Colors.secondary }]}>Excel</Text>
              </TouchableOpacity>
            </View>
          )}
        </Card>

        {/* Info */}
        <Card style={styles.infoCard}>
          <View style={styles.infoRow}>
            <Ionicons name="information-circle-outline" size={moderateScale(18)} color={Colors.primary} />
            <Text style={styles.infoText}>
              El reporte incluye: total de clientes, clientes con deuda, monto pendiente total, proveedores y deuda a proveedores.
            </Text>
          </View>
        </Card>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  title: { fontSize: Typography['2xl'], fontWeight: Typography.bold, color: Colors.textPrimary },
  scroll: { padding: Spacing.base, gap: Spacing.base },
  sectionLabel: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textSecondary },
  periodoRow: { flexDirection: 'row', gap: Spacing.sm },
  periodoBtn: {
    flex: 1, flexDirection: 'column', alignItems: 'center', gap: Spacing.xs,
    paddingVertical: Spacing.md, borderRadius: Radius.lg,
    backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border,
  },
  periodoBtnActive: { backgroundColor: Colors.primary, borderColor: Colors.primary },
  periodoLabel: { fontSize: Typography.xs, fontWeight: Typography.medium, color: Colors.textSecondary, textAlign: 'center' },
  periodoLabelActive: { color: Colors.white },
  descargaCard: { gap: Spacing.sm },
  descargaTitle: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  descargaSub: { fontSize: Typography.sm, color: Colors.textSecondary },
  btnsRow: { flexDirection: 'row', gap: Spacing.md, marginTop: Spacing.sm },
  formatBtn: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: Spacing.sm, paddingVertical: Spacing.lg, borderRadius: Radius.lg },
  formatLabel: { fontSize: Typography.base, fontWeight: Typography.bold },
  infoCard: {},
  infoRow: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'flex-start' },
  infoText: { fontSize: Typography.sm, color: Colors.textSecondary, flex: 1 },
});
