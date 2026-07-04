import React, { useEffect, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  Linking, Alert, ActivityIndicator,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { errorLogger, ErrorLog } from '../src/services/errorLogger';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../src/theme';

const SOPORTE_WHATSAPP = '51999999999'; // Cambia por tu número de soporte

export default function SoporteScreen() {
  const router = useRouter();
  const [logs, setLogs] = useState<ErrorLog[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    cargar();
  }, []);

  const cargar = async () => {
    setLoading(true);
    const l = await errorLogger.getLogs();
    setLogs(l);
    setLoading(false);
  };

  const contactarSoporte = async () => {
    const texto = await errorLogger.getTextoCompleto();
    const msg = encodeURIComponent(
      `Hola, necesito soporte con CaseritoAI.\n\n--- Logs de error ---\n${texto}`
    );
    const url = `whatsapp://send?phone=${SOPORTE_WHATSAPP}&text=${msg}`;
    const puedeAbrir = await Linking.canOpenURL(url);
    if (puedeAbrir) {
      Linking.openURL(url);
    } else {
      // Fallback: abrir email
      const emailUrl = `mailto:soporte@hameraidata.com?subject=Soporte CaseritoAI&body=${encodeURIComponent(texto)}`;
      Linking.openURL(emailUrl);
    }
  };

  const limpiarLogs = () => {
    Alert.alert(
      'Limpiar logs',
      '¿Estás seguro? Se eliminarán todos los registros de error.',
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Limpiar',
          style: 'destructive',
          onPress: async () => {
            await errorLogger.clear();
            setLogs([]);
            Toast.show({ type: 'success', text1: 'Logs eliminados' });
          },
        },
      ]
    );
  };

  const formatFecha = (iso: string) => {
    const d = new Date(iso);
    return `${d.toLocaleDateString('es-PE')} ${d.toLocaleTimeString('es-PE', { hour: '2-digit', minute: '2-digit' })}`;
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}>
          <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <Text style={styles.title}>Soporte</Text>
        <View style={{ width: moderateScale(22) }} />
      </View>

      <ScrollView contentContainerStyle={styles.scroll} showsVerticalScrollIndicator={false}>

        {/* Botón contactar soporte */}
        <TouchableOpacity style={styles.soporteBtn} onPress={contactarSoporte}>
          <Ionicons name="logo-whatsapp" size={moderateScale(24)} color={Colors.white} />
          <View>
            <Text style={styles.soporteBtnTitle}>Contactar soporte</Text>
            <Text style={styles.soporteBtnSub}>Envía los logs al equipo de soporte</Text>
          </View>
        </TouchableOpacity>

        {/* Sección de logs */}
        <View style={styles.logsHeader}>
          <Text style={styles.logsTitle}>
            Registros de error {logs.length > 0 ? `(${logs.length})` : ''}
          </Text>
          {logs.length > 0 && (
            <TouchableOpacity onPress={limpiarLogs}>
              <Text style={styles.limpiarBtn}>Limpiar</Text>
            </TouchableOpacity>
          )}
        </View>

        {loading ? (
          <ActivityIndicator color={Colors.primary} style={{ marginTop: Spacing.xl }} />
        ) : logs.length === 0 ? (
          <View style={styles.empty}>
            <Ionicons name="checkmark-circle" size={moderateScale(48)} color={Colors.secondary} />
            <Text style={styles.emptyTitle}>Sin errores registrados</Text>
            <Text style={styles.emptyText}>La app está funcionando correctamente</Text>
          </View>
        ) : (
          logs.map((log) => (
            <View key={log.id} style={styles.logCard}>
              <View style={styles.logHeader}>
                <View style={styles.logBadge}>
                  <Text style={styles.logBadgeText}>{log.contexto}</Text>
                </View>
                <Text style={styles.logFecha}>{formatFecha(log.fecha)}</Text>
              </View>
              <Text style={styles.logMsg}>{log.mensaje}</Text>
              {log.stack && <Text style={styles.logStack}>{log.stack}</Text>}
            </View>
          ))
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: Spacing.base, paddingVertical: Spacing.md,
  },
  title: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary },
  scroll: { padding: Spacing.base, paddingBottom: Spacing['4xl'] },
  soporteBtn: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.md,
    backgroundColor: '#25D366', borderRadius: Radius.xl,
    padding: Spacing.base, marginBottom: Spacing.xl, ...Shadow.md,
  },
  soporteBtnTitle: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.white },
  soporteBtnSub: { fontSize: Typography.xs, color: Colors.white + 'CC' },
  logsHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: Spacing.md },
  logsTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  limpiarBtn: { fontSize: Typography.sm, color: Colors.danger, fontWeight: Typography.medium },
  empty: { alignItems: 'center', paddingTop: Spacing['4xl'], gap: Spacing.sm },
  emptyTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  emptyText: { fontSize: Typography.sm, color: Colors.textSecondary },
  logCard: {
    backgroundColor: Colors.white, borderRadius: Radius.lg,
    padding: Spacing.md, marginBottom: Spacing.sm,
    borderLeftWidth: 3, borderLeftColor: Colors.danger, ...Shadow.sm,
  },
  logHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: Spacing.xs },
  logBadge: { backgroundColor: Colors.dangerLight, borderRadius: Radius.sm, paddingHorizontal: Spacing.sm, paddingVertical: 2 },
  logBadgeText: { fontSize: Typography.xs, color: Colors.danger, fontWeight: Typography.semibold },
  logFecha: { fontSize: Typography.xs, color: Colors.textSecondary },
  logMsg: { fontSize: Typography.sm, color: Colors.textPrimary, marginBottom: Spacing.xs },
  logStack: { fontSize: Typography.xs, color: Colors.gray400, fontFamily: 'monospace' },
});
