/**
 * Suscripción — [v2.3] SOLO muestra el estado de la cuenta.
 *
 * Política de pagos de Google Play: una app distribuida en Play no puede
 * vender acceso a funciones digitales con otro medio de pago (Culqi, web,
 * QR de Yape) ni mandar a pagar fuera desde dentro de la app. Por eso aquí
 * NO hay precios, planes a la venta, botones de pago ni enlaces de pago:
 * solo el estado, las fechas, los minutos de voz y la ayuda con la cuenta.
 * El cobro ocurre fuera de la app (correo / WhatsApp) y el plan se activa
 * en el servidor; "Actualizar estado" lo trae al instante.
 */
import React, { useEffect, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  ActivityIndicator, Alert, Linking,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import Toast from 'react-native-toast-message';

import { suscripcionApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { Card } from '../../components/common/Card';
import { Button } from '../../components/common/Button';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { Ayuda } from '../../components/common/Ayuda';
import { PremioPrueba } from '../../components/common/PremioPrueba';

const SOPORTE_WHATSAPP = '51975682160';

const BENEFICIOS = [
  'Clientes y fiados ilimitados',
  'Proveedores y compras ilimitadas',
  'Operaciones por voz con IA',
  'Reportes PDF y Excel ejecutivos',
  'Recordatorios por WhatsApp',
  'Sin límite diario de operaciones',
  'Soporte prioritario',
];

export default function SuscripcionScreen() {
  const router = useRouter();
  const { usuario, suscripcionEstado, actualizarSuscripcionEstado, logout } = useAuthStore();
  const [estado, setEstado] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [actualizando, setActualizando] = useState(false);
  const [voz, setVoz] = useState<any>(null);

  // Cuando el plan está vencido/cancelado, AuthGuard (_layout.tsx) fuerza esta
  // pantalla y bloquea las demás: no hay "atrás", la salida es "Cerrar sesión".
  const forzadaPorPlanVencido =
    !usuario?.es_superadmin && (suscripcionEstado === 'VENCIDA' || suscripcionEstado === 'CANCELADA');

  const cargar = () =>
    suscripcionApi.estado()
      .then((eRes) => {
        setEstado(eRes.data);
        suscripcionApi.consumoVoz().then((r) => setVoz(r.data)).catch(() => setVoz(null));
        // Sincroniza el authStore: si el plan se activó en el servidor, AuthGuard
        // desbloquea la app al instante.
        actualizarSuscripcionEstado(eRes.data.estado);
        return eRes.data;
      })
      .catch((e: any) => {
        Toast.show({ type: 'error', text1: 'Error al cargar suscripción', text2: mensajeErrorApi(e, '') });
        return null;
      });

  useEffect(() => {
    cargar().finally(() => setLoading(false));
  }, []);

  const handleActualizar = async () => {
    setActualizando(true);
    try {
      const e = await cargar();
      if (e?.estado === 'ACTIVA') {
        Toast.show({ type: 'success', text1: 'Tu plan está activo', text2: e.plan_nombre || undefined });
        if (forzadaPorPlanVencido) router.replace('/(tabs)');
      } else if (e) {
        Toast.show({ type: 'info', text1: 'Estado actualizado' });
      }
    } finally {
      setActualizando(false);
    }
  };

  const handleAyudaCuenta = async () => {
    const msg = encodeURIComponent(
      `Hola, necesito ayuda con mi cuenta de CaseritoAI.${usuario?.email ? `\nCorreo: ${usuario.email}` : ''}`
    );
    const app = `whatsapp://send?phone=${SOPORTE_WHATSAPP}&text=${msg}`;
    try {
      if (await Linking.canOpenURL(app)) return Linking.openURL(app);
      await Linking.openURL(`https://wa.me/${SOPORTE_WHATSAPP}?text=${msg}`);
    } catch {
      Toast.show({ type: 'error', text1: 'No se pudo abrir WhatsApp', text2: `Escríbenos al +${SOPORTE_WHATSAPP}` });
    }
  };

  const handleCerrarSesion = () => {
    Alert.alert(
      'Cerrar sesión',
      '¿Deseas cerrar sesión en este dispositivo?',
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Cerrar sesión',
          style: 'destructive',
          onPress: async () => {
            await logout();
            router.replace('/login');
          },
        },
      ]
    );
  };

  if (loading) return <ActivityIndicator style={{ flex: 1 }} color={Colors.primary} size="large" />;

  const esActiva = estado?.estado === 'ACTIVA';
  const esTrial  = estado?.estado === 'TRIAL';
  const esVencida = estado?.estado === 'VENCIDA' || estado?.estado === 'CANCELADA';

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={styles.scroll}>

        {/* Header */}
        <View style={styles.header}>
          {forzadaPorPlanVencido ? (
            <View style={{ width: moderateScale(22) }} />
          ) : (
            <TouchableOpacity onPress={() => router.back()}>
              <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
            </TouchableOpacity>
          )}
          <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.headerTitle, { flexShrink: 1 }]} numberOfLines={2}>Suscripción</Text><Ayuda id="suscripcion" /></View>
          {forzadaPorPlanVencido ? (
            <TouchableOpacity onPress={handleCerrarSesion}>
              <Ionicons name="log-out-outline" size={moderateScale(22)} color={Colors.textPrimary} />
            </TouchableOpacity>
          ) : (
            <View style={{ width: moderateScale(22) }} />
          )}
        </View>

        {forzadaPorPlanVencido && (
          <View style={styles.avisoBloqueo}>
            <Ionicons name="lock-closed" size={moderateScale(18)} color={Colors.danger} />
            <Text style={styles.avisoBloqueoText}>
              Tu plan no está activo. Por ahora el resto de la app queda bloqueado — tus datos siguen guardados sin ningún cambio.
            </Text>
          </View>
        )}

        {/* Estado actual */}
        <Card style={[styles.estadoCard, {
          borderColor: esActiva ? Colors.secondary : esVencida ? Colors.danger : Colors.warning,
        }]}>
          <View style={styles.estadoRow}>
            <Ionicons
              name={esActiva ? 'shield-checkmark' : esVencida ? 'shield-outline' : 'time-outline'}
              size={moderateScale(32)}
              color={esActiva ? Colors.secondary : esVencida ? Colors.danger : Colors.warning}
            />
            <View style={styles.estadoTexts}>
              <Text style={styles.estadoLabel}>Estado actual</Text>
              <Text style={[styles.estadoBadge, {
                color: esActiva ? Colors.secondary : esVencida ? Colors.danger : Colors.warning,
                backgroundColor: esActiva ? Colors.secondaryLight : esVencida ? Colors.dangerLight : Colors.warningLight,
              }]}>
                {esActiva ? '✓ Plan activo' : esVencida ? '✗ Plan no activo' : '⏱ Prueba gratuita'}
              </Text>
              {esActiva && estado?.plan_nombre && (
                <Text style={styles.planActivoLabel}>{estado.plan_nombre}</Text>
              )}
            </View>
          </View>

          {esTrial && (
            <View style={styles.trialInfo}>
              <View style={styles.trialStat}>
                <Text style={styles.trialNum}>{estado.dias_trial_restantes}</Text>
                <Text style={styles.trialLabel}>Días restantes</Text>
              </View>
              {estado.voz_prueba && !estado.voz_prueba.ilimitada && (
                <>
                  <View style={styles.trialDivider} />
                  <View style={styles.trialStat}>
                    <Text style={styles.trialNum}>{Math.max(0, Math.round((estado.voz_prueba.incluidos - estado.voz_prueba.usados) * 10) / 10)}</Text>
                    <Text style={styles.trialLabel}>Min. de voz</Text>
                  </View>
                </>
              )}
              {estado.trial_fin && (
                <>
                  <View style={styles.trialDivider} />
                  <View style={styles.trialStat}>
                    <Text style={styles.trialNum}>{estado.trial_fin.slice(8, 10)}/{estado.trial_fin.slice(5, 7)}</Text>
                    <Text style={styles.trialLabel}>Termina</Text>
                  </View>
                </>
              )}
            </View>
          )}

          {esActiva && estado.fecha_vencimiento && (
            <Text style={styles.vencimientoText}>
              Válido hasta: {format(new Date(estado.fecha_vencimiento), "d 'de' MMMM yyyy", { locale: es })}
            </Text>
          )}
        </Card>

        {/* Prueba gratuita: voz ilimitada hasta que termine */}
        {voz?.ilimitado_prueba && (
          <Card style={styles.planesCard}>
            <Text style={styles.planesTitulo}>Voz con IA ilimitada</Text>
            <Text style={styles.planesSub}>
              Durante tu prueba gratuita (hasta el {format(new Date(voz.periodo_fin + 'T12:00:00'), "d 'de' MMMM", { locale: es })}).
            </Text>
          </Card>
        )}

        {/* Premio de días extra por usar la app en la prueba */}
        {esTrial && <View style={{ marginTop: Spacing.md }}><PremioPrueba /></View>}

        {/* Minutos de voz del plan (en la prueba se ven arriba) */}
        {voz && !voz.es_trial && !voz.sin_limite && voz.minutos_incluidos > 0 && (
          <Card style={styles.planesCard}>
            <Text style={styles.planesTitulo}>Voz con IA</Text>
            <Text style={styles.planesSub}>
              {voz.minutos_usados} de {voz.minutos_incluidos} minutos usados · se renueva el {format(new Date(voz.periodo_fin + 'T12:00:00'), "d 'de' MMMM", { locale: es })}
            </Text>
            <View style={{ height: 8, borderRadius: 4, backgroundColor: Colors.gray200, overflow: 'hidden', marginTop: Spacing.sm }}>
              <View style={{ height: 8, width: `${Math.min(100, (voz.minutos_usados / voz.minutos_incluidos) * 100)}%`,
                             backgroundColor: voz.agotado ? Colors.danger : Colors.primary }} />
            </View>
            {voz.agotado && (
              <Text style={[styles.planesSub, { color: Colors.danger, marginTop: Spacing.sm }]}>
                Se agotaron los minutos de voz de este periodo. {usuario?.es_admin ? 'Puedes seguir registrando a mano.' : 'Avisa al administrador. Mientras tanto puedes registrar a mano.'}
              </Text>
            )}
          </Card>
        )}

        {/* Ya activo — qué incluye y renovación automática */}
        {esActiva && (
          <Card style={{ gap: Spacing.sm }}>
            <Text style={styles.activoTitle}>Tu plan incluye:</Text>
            {BENEFICIOS.map((b, i) => (
              <View key={i} style={styles.beneficioRow}>
                <Ionicons name="checkmark-circle" size={moderateScale(16)} color={Colors.secondary} />
                <Text style={styles.beneficioText}>{b}</Text>
              </View>
            ))}
            {(
              <TouchableOpacity style={styles.cancelarBtn} onPress={async () => {
                try {
                  await suscripcionApi.cancelar();
                  Toast.show({ type: 'success', text1: 'Renovación automática desactivada' });
                } catch (e: any) {
                  Toast.show({ type: 'error', text1: 'No se pudo desactivar', text2: mensajeErrorApi(e, '') });
                }
              }}>
                <Text style={styles.cancelarText}>Cancelar renovación automática</Text>
              </TouchableOpacity>
            )}
          </Card>
        )}

        {/* Cuenta: refrescar el estado y ayuda (sin pagos dentro de la app) */}
        <Card style={{ gap: Spacing.sm }}>
          <Text style={styles.activoTitle}>Tu cuenta</Text>
          <Text style={styles.beneficioText}>
            Si tu plan se activó o cambió, toca «Actualizar estado» para verlo al instante.
          </Text>
          <Button
            title="Actualizar estado"
            onPress={handleActualizar}
            loading={actualizando}
            fullWidth
            variant="outline"
          />
          <TouchableOpacity style={styles.ayudaBtn} onPress={handleAyudaCuenta} activeOpacity={0.8}>
            <Ionicons name="logo-whatsapp" size={moderateScale(18)} color={Colors.secondary} />
            <Text style={styles.ayudaText}>Ayuda con mi cuenta</Text>
          </TouchableOpacity>
        </Card>

      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  scroll: { padding: Spacing.base, gap: Spacing.base, paddingBottom: Spacing['3xl'] },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: Spacing.sm },
  headerTitle: { fontSize: Typography.xl, fontWeight: Typography.bold as any, color: Colors.textPrimary },
  avisoBloqueo: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    backgroundColor: Colors.dangerLight,
    borderRadius: Radius.md,
    padding: Spacing.md,
    marginBottom: Spacing.sm,
  },
  avisoBloqueoText: { flex: 1, fontSize: Typography.sm, color: Colors.danger, fontWeight: '600' as any },

  // Estado
  estadoCard: { borderWidth: 2 },
  estadoRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.md, marginBottom: Spacing.md },
  estadoTexts: { flex: 1 },
  estadoLabel: { fontSize: Typography.sm, color: Colors.textSecondary },
  estadoBadge: { fontSize: Typography.sm, fontWeight: '700', paddingHorizontal: Spacing.sm, paddingVertical: 2, borderRadius: Radius.full, alignSelf: 'flex-start', marginTop: Spacing.xs },
  planActivoLabel: { fontSize: Typography.xs, color: Colors.textSecondary, marginTop: 2 },
  trialInfo: { flexDirection: 'row', backgroundColor: Colors.gray100, borderRadius: Radius.lg, padding: Spacing.md },
  trialStat: { flex: 1, alignItems: 'center' },
  trialNum: { fontSize: Typography['2xl'], fontWeight: Typography.extrabold as any, color: Colors.textPrimary },
  trialLabel: { fontSize: Typography.xs, color: Colors.textSecondary, textAlign: 'center' },
  trialDivider: { width: 1, backgroundColor: Colors.border },
  vencimientoText: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: Spacing.md, textAlign: 'center' },

  // Planes
  planesCard: { gap: Spacing.base },
  planesTitulo: { fontSize: Typography.xl, fontWeight: '800' as any, color: Colors.textPrimary },
  planesSub: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: -Spacing.sm },
  planesGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm },
  planCard: {
    width: '47%',
    borderWidth: 1.5,
    borderColor: Colors.border,
    borderRadius: Radius.lg,
    padding: Spacing.md,
    gap: 4,
    backgroundColor: Colors.white,
    position: 'relative',
  },
  planCardActivo: {
    borderColor: Colors.primary,
    backgroundColor: '#EFF6FF',
  },
  planCheck: { position: 'absolute', top: 6, right: 6 },
  planNombre: { fontSize: Typography.sm, fontWeight: '700' as any, color: Colors.textPrimary, marginTop: 4 },
  planNombreActivo: { color: Colors.primary },
  planDispositivos: { fontSize: Typography.xs, color: Colors.textSecondary },
  planPrecioRow: { flexDirection: 'row', alignItems: 'baseline', gap: 2, marginTop: 4 },
  planPrecio: { fontSize: Typography.xl, fontWeight: '800' as any, color: Colors.textPrimary },
  planPrecioMes: { fontSize: Typography.xs, color: Colors.textSecondary },
  resumenPlan: { backgroundColor: Colors.gray100, borderRadius: Radius.md, padding: Spacing.sm },
  resumenText: { fontSize: Typography.sm, color: Colors.textPrimary, textAlign: 'center', fontWeight: '600' as any },
  beneficios: { gap: Spacing.xs },
  beneficioRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  beneficioText: { fontSize: Typography.sm, color: Colors.textPrimary, flex: 1 },
  cancelText: { fontSize: Typography.xs, color: Colors.textSecondary, textAlign: 'center' },

  // Activo
  activoTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold as any, color: Colors.textPrimary, marginBottom: Spacing.sm },
  cancelarBtn: { marginTop: Spacing.md, alignItems: 'center' },
  cancelarText: { fontSize: Typography.sm, color: Colors.danger, textDecorationLine: 'underline' },
  ayudaBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.sm, paddingVertical: Spacing.sm },
  ayudaText: { fontSize: Typography.sm, color: Colors.secondary, fontWeight: '700' as any },
});
