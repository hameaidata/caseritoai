import React, { useEffect, useState, useCallback, useMemo } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  RefreshControl, Alert, Image,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';

import { useAuthStore } from '../store/authStore';
import { suscripcionApi, clientesApi, proveedoresApi, inventarioApi } from '../services/api';
import { BannerSuscripcion } from '../components/common/BannerSuscripcion';
import { PremioPrueba } from '../components/common/PremioPrueba';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../theme';
import { Ayuda, AvisoAyuda } from '../components/common/Ayuda';

// Salvavidas para las peticiones del dashboard: sin esto, si la conexion
// queda "a medias" (el mismo problema de axios+RN en Android documentado en
// authStore.ts) las peticiones se quedan colgadas para siempre y el
// dashboard nunca sale de "cargando" ni muestra ningun error - queda
// mostrando ceros como si fueran datos reales, sin forma de saber que algo
// fallo.
function conLimiteDeTiempo<T>(promesa: Promise<T>, ms = 12000): Promise<T> {
  return Promise.race([
    promesa,
    new Promise<T>((_, reject) => setTimeout(() => reject(new Error('Tiempo de espera agotado')), ms)),
  ]);
}

export default function DashboardScreen() {
  const router = useRouter();
  const { usuario, personalizacion, logout, recargarSesion } = useAuthStore();
  const [limite, setLimite] = useState<any>(null);
  const [stats, setStats] = useState({ totalClientes: 0, clientesConDeuda: 0, montoClientes: 0, totalProveedores: 0, montoProveedores: 0, totalProductos: 0, alertasStock: 0 });
  const [refreshing, setRefreshing] = useState(false);
  // true solo cuando la carga fallo de verdad (red caida/timeout) - permite
  // distinguir "0 clientes de verdad" de "no se pudo saber cuantos hay",
  // que antes se veian identicos (ambos mostraban ceros en silencio).
  const [errorCarga, setErrorCarga] = useState(false);

  const colorPrimario = personalizacion.color_primario || Colors.primary;

  const cargar = useCallback(async (signal?: AbortSignal) => {
    try {
      const [limRes, cRes, pRes, invRes] = await Promise.all([
        conLimiteDeTiempo(suscripcionApi.limite()),
        conLimiteDeTiempo(clientesApi.listar()),
        conLimiteDeTiempo(proveedoresApi.listar()),
        conLimiteDeTiempo(inventarioApi.alertas()).catch(() => ({ data: { productos_bajo_stock: [], productos_por_vencer: [] } })),
      ]);
      if (signal?.aborted) return;
      setLimite(limRes.data);
      const clientes = cRes.data;
      const proveedores = pRes.data;
      const alertaData = invRes.data;
      const alertasTotal = (alertaData.productos_bajo_stock?.length || 0) + (alertaData.productos_por_vencer?.length || 0);
      setStats({
        totalClientes: clientes.length,
        // [v2.3] parseFloat(null) = NaN: el backend no manda montos de proveedores a los
        // empleados (saldo = null). Se suma 0 en vez de mostrar «S/NaN».
        clientesConDeuda: clientes.filter((c: any) => (parseFloat(c.saldo) || 0) > 0).length,
        montoClientes: clientes.reduce((s: number, c: any) => s + (parseFloat(c.saldo) || 0), 0),
        totalProveedores: proveedores.length,
        montoProveedores: proveedores.reduce((s: number, p: any) => s + (parseFloat(p.saldo) || 0), 0),
        totalProductos: (alertaData.productos_bajo_stock?.length || 0),
        alertasStock: alertasTotal,
      });
      setErrorCarga(false);
    } catch {
      if (!signal?.aborted) setErrorCarga(true);
    }
    finally { if (!signal?.aborted) setRefreshing(false); }
  }, []);

  const reintentar = useCallback(() => {
    setRefreshing(true);
    cargar();
    // Si el token quedo puesto pero `usuario` nunca se termino de cargar
    // (loadToken() se rindio por red caida al abrir la app - ver
    // authStore.ts), esto lo reintenta en silencio. No hace nada si
    // `usuario` ya esta cargado.
    if (!usuario) recargarSesion();
  }, [cargar, usuario, recargarSesion]);

  useEffect(() => {
    const ctrl = new AbortController();
    cargar(ctrl.signal);
    // Autocuracion silenciosa al entrar: si el arranque dejo `usuario` en
    // null (ver comentario de recargarSesion en authStore.ts), reintenta
    // sin que el usuario tenga que hacer nada.
    if (!usuario) recargarSesion();
    return () => ctrl.abort();
  }, []);

  const hora = new Date().getHours();
  const saludo = useMemo(() =>
    hora < 12 ? 'Buenos días' : hora < 19 ? 'Buenas tardes' : 'Buenas noches'
  , [hora]);

  const confirmarCerrarSesion = () => {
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

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <ScrollView
        showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={reintentar} colors={[colorPrimario]} />}
      >
        {/* Header */}
        <View style={styles.header}>
          <View style={styles.headerLeft}>
            {personalizacion.logo_base64 ? (
              <Image
                source={{ uri: `data:image/jpeg;base64,${personalizacion.logo_base64}` }}
                style={styles.logoImg}
                resizeMode="contain"
              />
            ) : (
              <View style={[styles.logoPlaceholder, { backgroundColor: colorPrimario + '22' }]}>
                <Text style={[styles.logoInicialText, { color: colorPrimario }]}>
                  {usuario?.nombre_negocio?.charAt(0)?.toUpperCase() || 'B'}
                </Text>
              </View>
            )}
            <View style={{ flex: 1 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.saludo, { flexShrink: 1 }]} numberOfLines={2}>{saludo} 👋</Text><Ayuda id="inicio" /></View>
              <Text style={styles.negocio} numberOfLines={1}>{usuario?.nombre_negocio}</Text>
            </View>
          </View>

          <View style={styles.headerBtns}>
            <TouchableOpacity onPress={() => router.push('/acerca')} style={styles.headerIconBtn}>
              <Ionicons name="help-circle-outline" size={moderateScale(20)} color={Colors.gray700} />
            </TouchableOpacity>
            <TouchableOpacity onPress={confirmarCerrarSesion} style={[styles.headerIconBtn, { backgroundColor: Colors.dangerLight }]}>
              <Ionicons name="log-out-outline" size={moderateScale(20)} color={Colors.danger} />
            </TouchableOpacity>
          </View>
        </View>

        {/* Aviso de carga fallida - antes esto quedaba en silencio y el
            dashboard mostraba ceros como si fueran datos reales. */}
        {errorCarga && (
          <TouchableOpacity style={styles.errorBanner} onPress={reintentar}>
            <Ionicons name="cloud-offline-outline" size={moderateScale(18)} color={Colors.danger} />
            <Text style={styles.errorBannerText}>
              No se pudo cargar la información. Toca para reintentar.
            </Text>
          </TouchableOpacity>
        )}

        {/* Banner trial */}
        {limite && (
          <BannerSuscripcion
            diasRestantes={limite.dias_trial_restantes}
            operacionesRestantes={limite.operaciones_restantes_hoy}
            esTrial={limite.es_trial}
          />
        )}

        {/* [v2.2] Prueba gratuita: días, voz y premio de días extra por usar la app */}
        {limite?.es_trial && <View style={{ paddingHorizontal: Spacing.base, marginTop: Spacing.md }}><PremioPrueba compacto /></View>}

        {/* Stats */}
        {/* [v2.3] Resumen suave: tarjetas blancas con un ícono en un círculo de color tenue.
            La deuda con proveedores es SOLO del administrador; el empleado ve únicamente
            lo que le deben los clientes (en una tarjeta a lo ancho). */}
        <View style={styles.statsGrid}>
          <TouchableOpacity activeOpacity={0.85} style={[styles.statCard, !usuario?.es_admin && styles.statCardAncho]}
            onPress={() => router.navigate('/(tabs)/clientes')}>
            <View style={[styles.statIcono, { backgroundColor: Colors.dangerLight }]}>
              <Ionicons name="people-outline" size={moderateScale(18)} color={Colors.danger} />
            </View>
            <View style={{ flex: usuario?.es_admin ? undefined : 1 }}>
              <Text style={styles.statLabel}>Te deben tus clientes</Text>
              <Text style={styles.statMonto} numberOfLines={1} adjustsFontSizeToFit>S/{stats.montoClientes.toFixed(2)}</Text>
              <Text style={styles.statSub}>{stats.clientesConDeuda} de {stats.totalClientes} {stats.totalClientes === 1 ? 'cliente' : 'clientes'} con deuda</Text>
            </View>
            {!usuario?.es_admin && <Ionicons name="chevron-forward" size={moderateScale(18)} color={Colors.gray400} />}
          </TouchableOpacity>

          {usuario?.es_admin && (
            <TouchableOpacity activeOpacity={0.85} style={styles.statCard} onPress={() => router.navigate('/(tabs)/proveedores')}>
              <View style={[styles.statIcono, { backgroundColor: Colors.warningLight }]}>
                <Ionicons name="storefront-outline" size={moderateScale(18)} color={Colors.warning} />
              </View>
              <Text style={styles.statLabel}>Debes a proveedores</Text>
              <Text style={styles.statMonto} numberOfLines={1} adjustsFontSizeToFit>S/{stats.montoProveedores.toFixed(2)}</Text>
              <Text style={styles.statSub}>{stats.totalProveedores} {stats.totalProveedores === 1 ? 'proveedor' : 'proveedores'}</Text>
            </TouchableOpacity>
          )}
        </View>

        {/* Accesos rápidos */}
        <AvisoAyuda />
        <Text style={styles.sectionTitle}>Acceso rápido</Text>
        <View style={styles.quickGrid}>

          {/* Fiados */}
          <TouchableOpacity style={[styles.quickCard, { backgroundColor: colorPrimario }]} onPress={() => router.navigate('/(tabs)/clientes')}>
            <Ionicons name="people" size={moderateScale(28)} color={Colors.white} />
            <Text style={styles.quickLabel}>Fiados</Text>
            <Text style={styles.quickSub}>Crédito a clientes</Text>
          </TouchableOpacity>

          {/* Ventas */}
          <TouchableOpacity style={[styles.quickCard, { backgroundColor: Colors.secondary }]} onPress={() => router.navigate('/(tabs)/ventas')}>
            <Ionicons name="receipt" size={moderateScale(28)} color={Colors.white} />
            <Text style={styles.quickLabel}>Ventas</Text>
            <Text style={styles.quickSub}>Caja rápida · Voz · QR</Text>
          </TouchableOpacity>

          {/* Stock / Inventario */}
          <TouchableOpacity style={[styles.quickCard, { backgroundColor: Colors.secondary + 'CC' }]} onPress={() => router.navigate('/(tabs)/inventario')}>
            <View style={{ position: 'relative' }}>
              <Ionicons name="cube" size={moderateScale(28)} color={Colors.white} />
              {stats.alertasStock > 0 && (
                <View style={styles.alertBadge}>
                  <Text style={styles.alertBadgeText}>{stats.alertasStock}</Text>
                </View>
              )}
            </View>
            <Text style={styles.quickLabel}>Stock</Text>
            <Text style={styles.quickSub}>
              {stats.alertasStock > 0 ? `${stats.alertasStock} alertas` : 'Sin alertas'}
            </Text>
          </TouchableOpacity>

          {/* Proveedores / Compras */}
          <TouchableOpacity style={[styles.quickCard, { backgroundColor: Colors.warning }]} onPress={() => router.navigate('/(tabs)/proveedores')}>
            <Ionicons name="storefront" size={moderateScale(28)} color={Colors.white} />
            <Text style={styles.quickLabel}>Compras</Text>
            <Text style={styles.quickSub}>Proveedores · Crédito</Text>
          </TouchableOpacity>

          {/* Reportes — [v2.3] solo el administrador (ya no está en el menú de abajo) */}
          {usuario?.es_admin && (
          <TouchableOpacity style={[styles.quickCard, { backgroundColor: Colors.gray600 }]} onPress={() => router.navigate('/(tabs)/reportes')}>
            <Ionicons name="bar-chart" size={moderateScale(28)} color={Colors.white} />
            <Text style={styles.quickLabel}>Reportes</Text>
            <Text style={styles.quickSub}>PDF y Excel</Text>
          </TouchableOpacity>
          )}

          {/* Solo administrador */}
          {usuario?.es_admin && (
            <>
              <TouchableOpacity style={[styles.quickCard, { backgroundColor: Colors.gray700 }]} onPress={() => router.push('/suscripcion')}>
                <Ionicons name="card" size={moderateScale(28)} color={Colors.white} />
                <Text style={styles.quickLabel}>Suscripción</Text>
                <Text style={styles.quickSub}>{limite?.es_trial ? 'En prueba' : 'Activa'}</Text>
              </TouchableOpacity>

              <TouchableOpacity style={[styles.quickCard, { backgroundColor: '#5B4A63' }]} onPress={() => router.push('/admin')}>
                <Ionicons name="shield-half" size={moderateScale(28)} color={Colors.white} />
                <Text style={styles.quickLabel}>Admin</Text>
                <Text style={styles.quickSub}>Usuarios · Logo · Colores</Text>
              </TouchableOpacity>
            </>
          )}
        </View>

      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: Spacing.base,
    gap: Spacing.sm,
  },
  headerLeft: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, flex: 1, minWidth: 0 },
  logoImg: { width: moderateScale(40), height: moderateScale(40), borderRadius: Radius.md },
  logoPlaceholder: {
    width: moderateScale(40),
    height: moderateScale(40),
    borderRadius: Radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  },
  logoInicialText: { fontSize: Typography.xl, fontWeight: Typography.bold },
  saludo: { fontSize: Typography.xs, color: Colors.textSecondary },
  negocio: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  headerBtns: { flexDirection: 'row', gap: Spacing.xs, flexShrink: 0 },
  headerIconBtn: { padding: Spacing.sm, backgroundColor: Colors.gray100, borderRadius: Radius.lg },
  errorBanner: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.xs,
    marginHorizontal: Spacing.base, marginTop: Spacing.sm,
    backgroundColor: Colors.dangerLight, borderRadius: Radius.md, padding: Spacing.sm,
  },
  errorBannerText: { flex: 1, fontSize: Typography.sm, color: Colors.danger },
  opsBanner: { marginHorizontal: Spacing.base, marginTop: Spacing.sm, backgroundColor: Colors.primaryLight, borderRadius: Radius.md, padding: Spacing.sm },
  opsText: { fontSize: Typography.sm, color: Colors.primary, textAlign: 'center' },
  opsBold: { fontWeight: Typography.bold },
  statsGrid: { flexDirection: 'row', gap: Spacing.sm, margin: Spacing.base },
  statCard: { flex: 1, backgroundColor: Colors.white, borderRadius: Radius.xl, borderWidth: 1, borderColor: Colors.border,
              padding: Spacing.base, gap: Spacing.xs, ...Shadow.sm },
  statCardAncho: { flexDirection: 'row', alignItems: 'center', gap: Spacing.md },
  statIcono: { width: moderateScale(36), height: moderateScale(36), borderRadius: moderateScale(18),
               alignItems: 'center', justifyContent: 'center', marginBottom: Spacing.xs },
  statLabel: { fontSize: Typography.xs, color: Colors.textSecondary, fontWeight: Typography.medium, letterSpacing: 0.2 },
  statMonto: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary, marginVertical: 2 },
  statSub: { fontSize: Typography.xs, color: Colors.gray400 },
  sectionTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary, marginHorizontal: Spacing.base, marginBottom: Spacing.sm },
  quickGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm, marginHorizontal: Spacing.base, marginBottom: Spacing.xl },
  quickCard: { width: '47.5%', borderRadius: Radius.xl, padding: Spacing.base, gap: Spacing.xs, ...Shadow.md },
  quickLabel: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.white },
  quickSub: { fontSize: Typography.xs, color: Colors.white + 'CC' },
  alertBadge: {
    position: 'absolute', top: -4, right: -8,
    backgroundColor: Colors.danger, borderRadius: 10,
    minWidth: 16, height: 16, alignItems: 'center', justifyContent: 'center',
    paddingHorizontal: 3,
  },
  alertBadgeText: { fontSize: 9, color: Colors.white, fontWeight: Typography.bold },
});
