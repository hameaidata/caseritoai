import React, { useEffect, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  ActivityIndicator, Alert,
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
import { CulqiCheckout, Autenticacion3DS, ResultadoPago } from '../../components/common/CulqiCheckout';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { Ayuda } from '../../components/common/Ayuda';
import { PremioPrueba } from '../../components/common/PremioPrueba';

const BENEFICIOS = [
  'Clientes y fiados ilimitados',
  'Proveedores y compras ilimitadas',
  'Operaciones por voz con IA',
  'Reportes PDF y Excel ejecutivos',
  'Recordatorios por WhatsApp',
  'Sin límite diario de operaciones',
  'Soporte prioritario',
];

interface Plan {
  dispositivos: number;
  precio_cents: number;
  precio_soles: number;
  nombre: string;
  // [v2.1] planes desde la tabla del sistema
  id?: string;
  descripcion?: string | null;
  minutos_voz_mes?: number;
  duracion_dias?: number;
  destacado?: boolean;
  culqi_public_key?: string | null;
}

const clavePlan = (p: Plan) => p.id ?? String(p.dispositivos);
const periodo = (p: Plan) => (!p.duracion_dias || p.duracion_dias === 30 ? '/mes' : `/${p.duracion_dias} días`);

export default function SuscripcionScreen() {
  const router = useRouter();
  const { usuario, suscripcionEstado, actualizarSuscripcionEstado, logout } = useAuthStore();
  const [estado, setEstado] = useState<any>(null);
  const [limite, setLimite] = useState<any>(null);
  const [planes, setPlanes] = useState<Plan[]>([]);
  const [planSeleccionado, setPlanSeleccionado] = useState<Plan | null>(null);
  const [culqiPublicKey, setCulqiPublicKey] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [pagando, setPagando] = useState(false);
  const [checkoutVisible, setCheckoutVisible] = useState(false);
  const [voz, setVoz] = useState<any>(null);
  // [v2.1] Cada plan se cobra en SU cuenta Culqi: se usa la clave pública del plan elegido.
  const clavePublica = planSeleccionado?.culqi_public_key || culqiPublicKey;

  // Pedido explícito del usuario: cuando el plan está vencido/cancelado,
  // AuthGuard (_layout.tsx) fuerza esta pantalla y bloquea cualquier otra -
  // no hay "atrás" a donde volver, así que el botón de retroceso normal no
  // aplica acá (mostrar uno que no lleva a ningún lado sería confuso). Se
  // reemplaza por "Cerrar sesión", la única salida real que le queda al
  // usuario aparte de pagar.
  const forzadaPorPlanVencido =
    !usuario?.es_superadmin && (suscripcionEstado === 'VENCIDA' || suscripcionEstado === 'CANCELADA');

  const cargar = () =>
    Promise.all([suscripcionApi.estado(), suscripcionApi.limite(), suscripcionApi.planes()])
      .then(([eRes, lRes, pRes]) => {
        setEstado(eRes.data);
        setLimite(lRes.data);
        const listaPlanes: Plan[] = pRes.data.planes;
        setPlanes(listaPlanes);
        setCulqiPublicKey(pRes.data.culqi_public_key || '');
        // Bodega Familiar (1 dispositivo) es el plan de entrada para el
        // mercado principal — bodegas y tiendas operadas por una familia.
        setPlanSeleccionado(prev => (prev && listaPlanes.find(p => clavePlan(p) === clavePlan(prev)))
          ?? listaPlanes.find(p => p.dispositivos === 1) ?? listaPlanes[0]);
        suscripcionApi.consumoVoz().then((r) => setVoz(r.data)).catch(() => setVoz(null));
        // Mantiene sincronizado el authStore global con lo que devuelve
        // /suscripcion/estado - así AuthGuard se entera al instante si el
        // plan ya se activó (o si de repente aparece vencido) sin esperar
        // a otro login ni a la revalidación en background.
        actualizarSuscripcionEstado(eRes.data.estado);
      })
      .catch((e: any) => Toast.show({ type: 'error', text1: 'Error al cargar suscripción', text2: mensajeErrorApi(e, '') }));

  useEffect(() => {
    cargar().finally(() => setLoading(false));
  }, []);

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

  const handlePagar = () => {
    if (!planSeleccionado) return;

    // Mientras Culqi no tenga claves reales configuradas (afiliación
    // pendiente — ver README), no se intenta cobrar: se manda una
    // solicitud por correo al desarrollador para activar el plan
    // manualmente, en vez de mostrar un checkout que no puede funcionar.
    if (!clavePublica) {
      handleSolicitarContacto();
      return;
    }

    Alert.alert(
      'Activar plan',
      `¿Activar ${planSeleccionado.nombre} por S/${planSeleccionado.precio_soles.toFixed(2)}${periodo(planSeleccionado)} para ${planSeleccionado.dispositivos} dispositivo(s) y ${planSeleccionado.minutos_voz_mes ?? 0} minutos de voz al mes?\n\nEn el siguiente paso ingresas los datos de tu tarjeta directamente en el formulario seguro de Culqi.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        { text: 'Continuar', onPress: () => setCheckoutVisible(true) },
      ]
    );
  };

  // Llamada real al backend — compartida entre el botón normal de
  // "solicitar por correo" (cuando Culqi no está configurado) y el aviso
  // de fallo de plataforma (cuando Culqi SÍ está configurado pero el
  // WebView no llegó a mostrarlo). Ambos casos terminan en lo mismo: avisar
  // al desarrollador por correo para coordinar el pago manualmente.
  const _enviarSolicitudContacto = async () => {
    if (!planSeleccionado) return;
    setPagando(true);
    try {
      const res = await suscripcionApi.solicitarContacto(planSeleccionado.dispositivos, planSeleccionado.id);
      Toast.show({ type: 'success', text1: 'Solicitud enviada', text2: res.data.mensaje });
    } catch (e: any) {
      Toast.show({
        type: 'error',
        text1: 'No se pudo enviar la solicitud',
        text2: e.response?.data?.detail || 'Intenta de nuevo en unos minutos',
      });
    } finally {
      setPagando(false);
    }
  };

  const handleSolicitarContacto = () => {
    if (!planSeleccionado) return;
    Alert.alert(
      'Solicitar activación',
      `Le avisaremos al equipo de CaseritoAI que quieres activar ${planSeleccionado.nombre} (${planSeleccionado.dispositivos} dispositivo(s), S/${planSeleccionado.precio_soles.toFixed(2)}/mes). Te contactaremos para coordinar el pago.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        { text: 'Enviar solicitud', onPress: _enviarSolicitudContacto },
      ]
    );
  };

  // Se dispara cuando Culqi SÍ está configurado pero la plataforma de pago
  // nunca llegó a mostrarse (sin internet, WebView colgado, dominio de
  // Culqi bloqueado, etc. — ver CulqiCheckout.tsx). En vez de solo mostrar
  // un error y dejar al negocio sin poder pagar, se le ofrece el mismo
  // camino de contacto por correo que se usa mientras Culqi está pausado.
  const handleFalloPlataforma = (mensaje: string) => {
    setCheckoutVisible(false);
    if (!planSeleccionado) return;
    Alert.alert(
      'No se pudo mostrar la plataforma de pago',
      `${mensaje}\n\n¿Quieres que te contactemos por correo para coordinar el pago de ${planSeleccionado.nombre} manualmente?`,
      [
        { text: 'Cancelar', style: 'cancel' },
        { text: 'Contactar por correo', onPress: _enviarSolicitudContacto },
      ]
    );
  };

  // [v2.1] El cobro lo hace CulqiCheckout (incluida la validación 3DS del banco):
  // la pantalla solo le pasa cómo llamar al backend y qué hacer al terminar.
  const procesarPago = async (token: string, device: string | null, auth3ds?: Autenticacion3DS) => {
    if (!planSeleccionado) throw new Error('Selecciona un plan');
    const res = await suscripcionApi.pagar(token, planSeleccionado.dispositivos, device, auth3ds, planSeleccionado.id);
    return res.data as ResultadoPago;
  };

  const handlePagoExitoso = async (mensaje: string) => {
    setCheckoutVisible(false);
    Toast.show({ type: 'success', text1: '¡Pago exitoso!', text2: mensaje });
    setPagando(true);
    try {
      await cargar();
    } finally {
      setPagando(false);
    }
  };

  const handleErrorCheckout = (mensaje: string) => {
    setCheckoutVisible(false);
    Toast.show({ type: 'error', text1: 'Pago no procesado', text2: mensaje });
  };

  if (loading) return <ActivityIndicator style={{ flex: 1 }} color={Colors.primary} size="large" />;

  const esActiva = estado?.estado === 'ACTIVA';
  const esTrial  = estado?.estado === 'TRIAL';
  const esVencida = estado?.estado === 'VENCIDA';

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
              Tu plan venció. El resto de la app queda bloqueado hasta que renueves — tus datos siguen guardados sin ningún cambio.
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
                {esActiva ? '✓ Plan activo' : esVencida ? '✗ Vencida' : '⏱ Prueba gratuita'}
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

        {/* [v2.1] Prueba gratuita: voz ilimitada hasta que termine */}
        {voz?.ilimitado_prueba && (
          <Card style={styles.planesCard}>
            <Text style={styles.planesTitulo}>Voz con IA ilimitada</Text>
            <Text style={styles.planesSub}>
              Durante tu prueba gratuita (hasta el {format(new Date(voz.periodo_fin + 'T12:00:00'), "d 'de' MMMM", { locale: es })}).
              Después, elige un plan para seguir usando CaseritoAI.
            </Text>
          </Card>
        )}

        {/* [v2.2] Premio de días extra por usar la app en la prueba */}
        {esTrial && <View style={{ marginTop: Spacing.md }}><PremioPrueba /></View>}

        {/* [v2.1] Minutos de voz del plan (en la prueba se ven arriba) */}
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
                Se agotaron los minutos de voz de este periodo. {usuario?.es_admin ? 'Elige un plan con más minutos.' : 'Avisa al administrador.'}
              </Text>
            )}
          </Card>
        )}

        {/* Selector de planes */}
        {/* [v2.1] Con plan activo, el administrador también puede mejorarlo (p. ej. al
            agotar los minutos de voz): el pago suma días y aplica el nuevo plan al instante. */}
        {(!esActiva || usuario?.es_admin) && planes.length > 0 && (
          <Card style={styles.planesCard}>
            <Text style={styles.planesTitulo}>{esActiva ? 'Mejora o renueva tu plan' : 'Elige tu plan'}</Text>
            <Text style={styles.planesSub}>
              {esActiva ? 'Se aplica al instante y se suman los días que te quedan' : 'Un precio por mes · Cancela cuando quieras'}
            </Text>

            <View style={styles.planesGrid}>
              {planes.map((plan) => {
                const seleccionado = !!planSeleccionado && clavePlan(planSeleccionado) === clavePlan(plan);
                return (
                  <TouchableOpacity
                    key={clavePlan(plan)}
                    style={[styles.planCard, seleccionado && styles.planCardActivo]}
                    onPress={() => setPlanSeleccionado(plan)}
                    activeOpacity={0.8}
                  >
                    {seleccionado && (
                      <View style={styles.planCheck}>
                        <Ionicons name="checkmark-circle" size={moderateScale(16)} color={Colors.primary} />
                      </View>
                    )}
                    <Ionicons
                      name={
                        plan.dispositivos === 1 ? 'phone-portrait' :
                        plan.dispositivos === 3 ? 'people' :
                        plan.dispositivos === 5 ? 'business' : 'storefront'
                      }
                      size={moderateScale(26)}
                      color={seleccionado ? Colors.primary : Colors.textSecondary}
                    />
                    <Text style={[styles.planNombre, seleccionado && styles.planNombreActivo]}>
                      {plan.nombre}
                    </Text>
                    <Text style={[styles.planDispositivos, seleccionado && { color: Colors.primary }]}>
                      {plan.dispositivos} {plan.dispositivos === 1 ? 'celular' : 'celulares'}
                    </Text>
                    {!!plan.minutos_voz_mes && (
                      <Text style={styles.planDispositivos}>{plan.minutos_voz_mes} min de voz/mes</Text>
                    )}
                    <View style={styles.planPrecioRow}>
                      <Text style={[styles.planPrecio, seleccionado && { color: Colors.primary }]}>
                        S/{plan.precio_soles.toFixed(0)}
                      </Text>
                      <Text style={styles.planPrecioMes}>{periodo(plan)}</Text>
                    </View>
                  </TouchableOpacity>
                );
              })}
            </View>

            {planSeleccionado && (
              <View style={styles.resumenPlan}>
                <Text style={styles.resumenText}>
                  {planSeleccionado.nombre} · {planSeleccionado.dispositivos} dispositivo(s) · {planSeleccionado.minutos_voz_mes ?? 0} min de voz · S/{planSeleccionado.precio_soles.toFixed(2)}{periodo(planSeleccionado)}
                </Text>
              </View>
            )}

            {/* Beneficios */}
            <View style={styles.beneficios}>
              {BENEFICIOS.map((b, i) => (
                <View key={i} style={styles.beneficioRow}>
                  <Ionicons name="checkmark-circle" size={moderateScale(16)} color={Colors.secondary} />
                  <Text style={styles.beneficioText}>{b}</Text>
                </View>
              ))}
            </View>

            <Button
              title={
                !planSeleccionado ? 'Selecciona un plan' :
                !clavePublica ? `Solicitar ${planSeleccionado.nombre} por correo` :
                `Activar ${planSeleccionado.nombre} — S/${planSeleccionado.precio_soles.toFixed(2)}${periodo(planSeleccionado)}`
              }
              onPress={handlePagar}
              loading={pagando}
              fullWidth
              size="lg"
              disabled={!planSeleccionado}
            />

            {!clavePublica && planSeleccionado && (
              <Text style={styles.cancelText}>
                Los pagos en línea aún no están habilitados — te contactaremos por correo para coordinar la activación.
              </Text>
            )}
            <Text style={styles.cancelText}>Sin permanencia · Cancela cuando quieras</Text>
          </Card>
        )}

        {/* Ya activo — beneficios y cancelar */}
        {esActiva && (
          <Card style={{ gap: Spacing.sm }}>
            <Text style={styles.activoTitle}>Tu plan incluye:</Text>
            {BENEFICIOS.map((b, i) => (
              <View key={i} style={styles.beneficioRow}>
                <Ionicons name="checkmark-circle" size={moderateScale(16)} color={Colors.secondary} />
                <Text style={styles.beneficioText}>{b}</Text>
              </View>
            ))}
            <TouchableOpacity style={styles.cancelarBtn} onPress={async () => {
              await suscripcionApi.cancelar();
              Toast.show({ type: 'success', text1: 'Renovación automática desactivada' });
            }}>
              <Text style={styles.cancelarText}>Cancelar renovación automática</Text>
            </TouchableOpacity>
          </Card>
        )}

      </ScrollView>

      {planSeleccionado && (
        <CulqiCheckout
          visible={checkoutVisible}
          publicKey={clavePublica}
          amountCents={planSeleccionado.precio_cents}
          title={`CaseritoAI — ${planSeleccionado.nombre}`}
          email={usuario?.email}
          procesarPago={procesarPago}
          onExito={handlePagoExitoso}
          onCancel={() => setCheckoutVisible(false)}
          onError={handleErrorCheckout}
          onFalloPlataforma={handleFalloPlataforma}
        />
      )}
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
});
