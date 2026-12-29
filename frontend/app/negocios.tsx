/**
 * Panel de desarrollador — SOLO visible para es_superadmin. Lista todos los
 * negocios clientes con su estado de plan/pago, permite confirmar pagos
 * manuales (Yape/transferencia, mientras Culqi esta pausado) y asignar la
 * clave OpenAI propia de cada negocio — esto último ya NO lo puede tocar
 * el admin de cada negocio (ver feedback del desarrollador, 2026-07-14):
 * los tokens de OpenAI no deben ser visibles/editables para el dueño de la
 * bodega/tienda, solo para el dueño de CaseritoAI.
 *
 * El backend ya rechaza todo esto con 403 si el usuario no es es_superadmin
 * (ver _solo_superadmin en suscripcion.py) — este chequeo en el front es
 * solo para no mostrar la pantalla, no reemplaza esa protección.
 */
import React, { useEffect, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity, ActivityIndicator, TextInput, RefreshControl, Switch, Linking, Share,
} from 'react-native';
import { Modal } from '../src/components/common/Modal';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { format, formatDistanceToNow } from 'date-fns';
import { es } from 'date-fns/locale';
import Toast from 'react-native-toast-message';

import { adminNegociosApi } from '../src/services/api';
import { useAuthStore } from '../src/store/authStore';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../src/theme';
import { mensajeErrorApi } from '../src/utils/mensajeErrorApi';
import { CodigoPais, PAISES, PAIS_POR_DEFECTO, errorRuc, etiquetaId, tipoRuc } from '../src/utils/ruc';
import { soloDecimal, soloEntero } from '../src/utils/numeros';

interface NegocioItem {
  negocio_id: string;
  nombre: string;
  celular: string | null;
  estado: 'TRIAL' | 'ACTIVA' | 'VENCIDA' | 'CANCELADA';
  plan_nombre: string | null;
  fecha_vencimiento: string | null;
  dias_trial_restantes: number;
  max_dispositivos: number;
  openai_api_key_configurada: boolean;
  solicitud_pendiente: boolean;
  solicitud_fecha: string | null;
  solicitud_dispositivos: number | null;
  ultimo_pago_monto_cents: number | null;
  ultimo_pago_fecha: string | null;
  // [v2.1] Identificación fiscal
  pais: string;
  ruc: string | null;
  etiqueta_id: string;
  datos_pendientes: string[];
  // [v2.2] Servicio adicional: lectura de boletas/facturas (foto o PDF)
  lectura_documentos_activa: boolean;
  lectura_documentos_cupo: number;
  lectura_documentos_usados: number;
  lectura_documentos_solicitada: string | null;
  // [v2.2] Contacto, ubicación, plan detallado, consumo de IA y uso
  lectura_documentos_solicitante?: string | null;
  lectura_documentos_mensaje?: string | null;
  solicitud_email?: string | null;
  solicitud_plan?: string | null;
  direccion?: string | null;
  creado?: string | null;
  admin_nombre?: string | null;
  admin_email?: string | null;
  usuarios?: number;
  plan?: { nombre: string | null; precio_cents: number | null; dispositivos: number | null; minutos_voz_mes: number | null;
           duracion_dias: number | null; inicio: string | null; vence: string | null; renovacion: boolean } | null;
  prueba?: { inicio: string; fin: string; dias: number; premio_aplicado: boolean } | null;
  ia?: { llamadas: number; minutos_voz: number; tokens_entrada: number; tokens_salida: number; costo_usd: number;
         costo_global_usd: number; costo_total_usd: number; tokens_total_entrada?: number; tokens_total_salida?: number };
  uso?: { minutos_30d: number; dias_activos_30d: number; ultima_actividad: string | null; ultimo_login?: string | null;
          medido_desde?: string; ventas_mes: number; ventas_mes_total: number };
}

interface Resumen { total: number; prueba: number; activos: number; vencidos: number; solicitudes: number;
  ia_costo_mes_usd: number; ia_costo_global_mes_usd: number; ia_minutos_voz_mes: number; ia_tokens_mes: number;
  minutos_uso_30d: number; activos_7d: number }

type Filtro = 'TODOS' | 'TRIAL' | 'ACTIVA' | 'VENCIDA' | 'SOLICITUDES';
const FILTROS: { valor: Filtro; texto: string }[] = [
  { valor: 'TODOS', texto: 'Todos' }, { valor: 'SOLICITUDES', texto: 'Solicitudes' },
  { valor: 'TRIAL', texto: 'En prueba' }, { valor: 'ACTIVA', texto: 'Activos' }, { valor: 'VENCIDA', texto: 'Vencidos' },
];

const sinTildes = (t: string) => (t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
const fecha = (iso?: string | null) => (iso ? format(new Date(iso.length === 10 ? iso + 'T12:00:00' : iso), 'd MMM yyyy', { locale: es }) : '—');
const hace = (iso?: string | null) => (iso ? formatDistanceToNow(new Date(iso), { locale: es, addSuffix: true }) : 'nunca');
const horas = (min: number) => (min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`);
const miles = (n: number) => (n || 0).toLocaleString('es-PE');
const usd = (n: number) => `US$ ${(n || 0).toFixed(n && n < 1 ? 4 : 2)}`;

const COLOR_ESTADO: Record<string, string> = {
  TRIAL: Colors.warning,
  ACTIVA: Colors.secondary,
  VENCIDA: Colors.danger,
  CANCELADA: Colors.gray400,
};

const LABEL_ESTADO: Record<string, string> = {
  TRIAL: 'Prueba',
  ACTIVA: 'Activo',
  VENCIDA: 'Vencido',
  CANCELADA: 'Cancelado',
};

const DISPOSITIVOS_OPCIONES = [1, 3, 5, 10];

export default function NegociosDesarrolladorScreen() {
  const router = useRouter();
  const usuario = useAuthStore((s) => s.usuario);

  const [cargando, setCargando] = useState(true);
  const [refrescando, setRefrescando] = useState(false);
  const [negocios, setNegocios] = useState<NegocioItem[]>([]);
  const [resumen, setResumen] = useState<Resumen | null>(null);
  const [busqueda, setBusqueda] = useState('');
  const [filtro, setFiltro] = useState<Filtro>('TODOS');
  const [abiertos, setAbiertos] = useState<Record<string, boolean>>({});

  // Modal confirmar pago
  const [pagoVisible, setPagoVisible] = useState(false);
  const [pagoTarget, setPagoTarget] = useState<NegocioItem | null>(null);
  const [pagoDispositivos, setPagoDispositivos] = useState(1);
  const [pagoMontoSoles, setPagoMontoSoles] = useState('');
  const [pagoDias, setPagoDias] = useState('30');
  const [guardandoPago, setGuardandoPago] = useState(false);

  // Modal clave OpenAI
  const [keyVisible, setKeyVisible] = useState(false);
  const [keyTarget, setKeyTarget] = useState<NegocioItem | null>(null);
  const [keyValor, setKeyValor] = useState('');
  const [guardandoKey, setGuardandoKey] = useState(false);

  // [v2.2] Modal servicio de lectura de documentos
  const [docTarget, setDocTarget] = useState<NegocioItem | null>(null);
  const [docActiva, setDocActiva] = useState(false);
  const [docCupo, setDocCupo] = useState('');
  const [guardandoDoc, setGuardandoDoc] = useState(false);

  // [v2.1] Modal corregir RUC/RUT/NIT
  const [idTarget, setIdTarget] = useState<NegocioItem | null>(null);
  const [idPais, setIdPais] = useState<CodigoPais>(PAIS_POR_DEFECTO);
  const [idValor, setIdValor] = useState('');
  const [idError, setIdError] = useState<string | undefined>();
  const [guardandoId, setGuardandoId] = useState(false);

  useEffect(() => {
    if (!usuario?.es_superadmin) return;
    cargar();
  }, []);

  const cargar = async () => {
    try {
      const res = await adminNegociosApi.listar();
      setNegocios(res.data.negocios);
      setResumen(res.data.resumen || null);
    } catch {
      Toast.show({ type: 'error', text1: 'No se pudo cargar la lista de negocios' });
    } finally {
      setCargando(false);
      setRefrescando(false);
    }
  };

  const onRefresh = () => {
    setRefrescando(true);
    cargar();
  };

  const abrirPago = (negocio: NegocioItem) => {
    setPagoTarget(negocio);
    setPagoDispositivos(negocio.solicitud_dispositivos || 1);
    setPagoMontoSoles('');
    setPagoDias('30');
    setPagoVisible(true);
  };

  const confirmarPago = async () => {
    if (!pagoTarget) return;
    const montoCents = Math.round(parseFloat(pagoMontoSoles) * 100);
    if (!montoCents || montoCents <= 0) {
      Toast.show({ type: 'error', text1: 'Ingresa el monto real depositado' });
      return;
    }
    const dias = parseInt(pagoDias, 10) || 30;
    setGuardandoPago(true);
    try {
      await adminNegociosApi.confirmarPago(pagoTarget.negocio_id, {
        dispositivos: pagoDispositivos,
        monto_cents: montoCents,
        dias,
      });
      Toast.show({ type: 'success', text1: `Plan activado para ${pagoTarget.nombre}` });
      setPagoVisible(false);
      cargar();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al confirmar el pago') });
    } finally {
      setGuardandoPago(false);
    }
  };

  const abrirKey = (negocio: NegocioItem) => {
    setKeyTarget(negocio);
    setKeyValor('');
    setKeyVisible(true);
  };

  const guardarKey = async () => {
    if (!keyTarget) return;
    setGuardandoKey(true);
    try {
      await adminNegociosApi.actualizarOpenaiKey(keyTarget.negocio_id, {
        openai_api_key: keyValor.trim() || null,
      });
      Toast.show({ type: 'success', text1: 'Clave OpenAI actualizada' });
      setKeyVisible(false);
      cargar();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al guardar') });
    } finally {
      setGuardandoKey(false);
    }
  };

  const abrirDocumentos = (n: NegocioItem) => {
    setDocTarget(n);
    setDocActiva(n.lectura_documentos_activa || !!n.lectura_documentos_solicitada);
    setDocCupo(n.lectura_documentos_cupo ? String(n.lectura_documentos_cupo) : '50');
  };

  const guardarDocumentos = async () => {
    if (!docTarget) return;
    const cupo = parseInt(docCupo, 10) || 0;
    if (docActiva && cupo <= 0) { Toast.show({ type: 'error', text1: 'Indica cuántos documentos al mes' }); return; }
    setGuardandoDoc(true);
    try {
      await adminNegociosApi.configurarLecturaDocumentos(docTarget.negocio_id, { activa: docActiva, cupo });
      Toast.show({ type: 'success', text1: docActiva ? `Servicio activo · ${cupo} documentos/mes` : 'Servicio desactivado' });
      setDocTarget(null);
      cargar();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al guardar') });
    } finally { setGuardandoDoc(false); }
  };

  const abrirIdentificacion = (negocio: NegocioItem) => {
    setIdTarget(negocio);
    setIdPais((negocio.pais as CodigoPais) || PAIS_POR_DEFECTO);
    setIdValor(negocio.ruc || '');
    setIdError(undefined);
  };

  const guardarIdentificacion = async () => {
    if (!idTarget) return;
    const e = errorRuc(idValor, idPais);
    if (e) { setIdError(e); return; }
    setGuardandoId(true);
    try {
      await adminNegociosApi.corregirIdentificacion(idTarget.negocio_id, { pais: idPais, ruc: idValor });
      Toast.show({ type: 'success', text1: `${etiquetaId(idPais)} actualizado` });
      setIdTarget(null);
      cargar();
    } catch (err: any) {
      setIdError(mensajeErrorApi(err, 'Error al guardar'));
    } finally {
      setGuardandoId(false);
    }
  };

  // Guard: si por alguna razón se navega acá sin ser superadmin, no se
  // renderiza nada (el backend igual rechazaría cualquier request).
  if (!usuario?.es_superadmin) {
    return (
      <SafeAreaView style={styles.safe}>
        <View style={styles.bloqueado}>
          <Ionicons name="lock-closed" size={moderateScale(40)} color={Colors.textSecondary} />
          <Text style={styles.bloqueadoTexto}>No tienes acceso a esta pantalla</Text>
        </View>
      </SafeAreaView>
    );
  }

  const abrirEnlace = (url: string) => Linking.openURL(url).catch(() => Toast.show({ type: 'error', text1: 'No se pudo abrir' }));
  const whatsapp = (cel?: string | null) => {
    const d = (cel || '').replace(/\D/g, '');
    if (d) abrirEnlace(`https://wa.me/${d.length === 9 ? '51' + d : d}`);
  };
  // [v2.3] Enlace de pago seguro (landing /pagar): se abre WhatsApp con el mensaje listo
  // o, sin celular, el menú de compartir.
  const enviarEnlacePago = async (n: NegocioItem) => {
    try {
      const { data } = await adminNegociosApi.enlacePago(n.negocio_id);
      const d = (data.celular || n.celular || '').replace(/\D/g, '');
      if (d) abrirEnlace(`https://wa.me/${d.length === 9 ? '51' + d : d}?text=${encodeURIComponent(data.mensaje_whatsapp)}`);
      else await Share.share({ message: data.mensaje_whatsapp });
    } catch (e: any) {
      Toast.show({ type: 'error', text1: 'No se pudo crear el enlace de pago', text2: mensajeErrorApi(e, '') });
    }
  };
  const correo = (email?: string | null, asunto = 'CaseritoAI') => email && abrirEnlace(`mailto:${email}?subject=${encodeURIComponent(asunto)}`);
  const ubicar = (n: NegocioItem) =>
    abrirEnlace(`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(n.direccion ? `${n.direccion}, Perú` : `${n.nombre} Perú`)}`);
  const tieneSolicitud = (n: NegocioItem) => n.solicitud_pendiente || (!!n.lectura_documentos_solicitada && !n.lectura_documentos_activa);
  const q = sinTildes(busqueda.trim());
  const visibles = negocios.filter((n) => {
    if (filtro === 'SOLICITUDES' && !tieneSolicitud(n)) return false;
    if (filtro === 'TRIAL' && n.estado !== 'TRIAL') return false;
    if (filtro === 'ACTIVA' && n.estado !== 'ACTIVA') return false;
    if (filtro === 'VENCIDA' && n.estado !== 'VENCIDA' && n.estado !== 'CANCELADA') return false;
    if (!q) return true;
    return [n.nombre, n.ruc, n.admin_email, n.admin_nombre, n.celular, n.direccion].some((v) => sinTildes(v || '').includes(q));
  });

  const pendientes = negocios.filter((n) => n.solicitud_pendiente);
  const sinRuc = negocios.filter((n) => n.datos_pendientes?.length > 0);
  const pidenDocs = negocios.filter((n) => n.lectura_documentos_solicitada && !n.lectura_documentos_activa);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}>
          <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <Text style={styles.title}>Negocios y pagos</Text>
        <View style={{ width: moderateScale(22) }} />
      </View>

      {cargando ? (
        <ActivityIndicator style={{ marginTop: Spacing.xl }} color={Colors.primary} />
      ) : (
        <ScrollView
          contentContainerStyle={styles.scroll}
          refreshControl={<RefreshControl refreshing={refrescando} onRefresh={onRefresh} />}
        >
          {resumen && (
            <View style={styles.resumen}>
              <View style={styles.resumenFila}>
                {[['Negocios', resumen.total], ['En prueba', resumen.prueba], ['Activos', resumen.activos], ['Vencidos', resumen.vencidos]].map(([t, v]) => (
                  <View key={String(t)} style={styles.resumenItem}>
                    <Text style={styles.resumenNum}>{v}</Text>
                    <Text style={styles.resumenTxt}>{t}</Text>
                  </View>
                ))}
              </View>
              <Text style={styles.resumenLinea}>
                IA este mes: {usd(resumen.ia_costo_mes_usd)} ({usd(resumen.ia_costo_global_mes_usd)} con tu clave global) · {resumen.ia_minutos_voz_mes} min de voz · {miles(resumen.ia_tokens_mes)} tokens
              </Text>
              <Text style={styles.resumenLinea}>
                Uso de la app (30 días): {horas(resumen.minutos_uso_30d)} · {resumen.activos_7d} negocio(s) activo(s) en los últimos 7 días
              </Text>
            </View>
          )}

          <View style={styles.buscador}>
            <Ionicons name="search" size={moderateScale(18)} color={Colors.gray400} />
            <TextInput style={styles.buscadorInput} value={busqueda} onChangeText={setBusqueda}
              placeholder="Buscar por nombre, RUC, correo o celular" placeholderTextColor={Colors.gray400} autoCapitalize="none" />
            {busqueda ? <TouchableOpacity onPress={() => setBusqueda('')}><Ionicons name="close-circle" size={moderateScale(18)} color={Colors.gray400} /></TouchableOpacity> : null}
          </View>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.filtros}>
            {FILTROS.map((f) => (
              <TouchableOpacity key={f.valor} style={[styles.filtro, filtro === f.valor && styles.filtroActivo]} onPress={() => setFiltro(f.valor)}>
                <Text style={[styles.filtroTexto, filtro === f.valor && styles.filtroTextoActivo]}>
                  {f.texto}{f.valor === 'SOLICITUDES' && resumen?.solicitudes ? ` (${resumen.solicitudes})` : ''}
                </Text>
              </TouchableOpacity>
            ))}
          </ScrollView>

          {pendientes.length > 0 && (
            <View style={styles.avisoBox}>
              <Ionicons name="notifications-outline" size={moderateScale(18)} color={Colors.warning} />
              <Text style={styles.avisoTexto}>
                {pendientes.length} {pendientes.length === 1 ? 'negocio tiene' : 'negocios tienen'} una solicitud de plan pendiente de confirmar.
              </Text>
            </View>
          )}

          {pidenDocs.length > 0 && (
            <View style={styles.avisoBox}>
              <Ionicons name="mail-unread-outline" size={moderateScale(18)} color={Colors.warning} />
              <Text style={styles.avisoTexto}>
                {pidenDocs.length} {pidenDocs.length === 1 ? 'negocio pidió' : 'negocios pidieron'} el servicio de lectura de boletas/facturas: {pidenDocs.map((n) => n.nombre).join(', ')}.
              </Text>
            </View>
          )}

          {sinRuc.length > 0 && (
            <View style={styles.avisoBox}>
              <Ionicons name="document-text-outline" size={moderateScale(18)} color={Colors.warning} />
              <Text style={styles.avisoTexto}>
                {sinRuc.length} {sinRuc.length === 1 ? 'negocio no tiene' : 'negocios no tienen'} RUC/RUT/NIT válido.
                Su administrador lo verá al entrar, o puedes corregirlo con "Corregir RUC".
              </Text>
            </View>
          )}

          {negocios.length === 0 ? (
            <Text style={styles.vacioTexto}>Aún no hay negocios registrados.</Text>
          ) : visibles.length === 0 ? (
            <Text style={styles.vacioTexto}>Ningún negocio coincide con la búsqueda.</Text>
          ) : (
            visibles.map((n) => {
              const abierto = !!abiertos[n.negocio_id];
              const ia = n.ia; const uso = n.uso; const plan = n.plan;
              const pideDocs = !!n.lectura_documentos_solicitada && !n.lectura_documentos_activa;
              return (
              <View key={n.negocio_id} style={[styles.card, tieneSolicitud(n) && { borderColor: Colors.warning }]}>
                <View style={styles.cardHeader}>
                  <Text style={styles.nombre} numberOfLines={2}>{n.nombre}</Text>
                  <View style={[styles.badge, { backgroundColor: COLOR_ESTADO[n.estado] + '20' }]}>
                    <Text style={[styles.badgeTexto, { color: COLOR_ESTADO[n.estado] }]}>{LABEL_ESTADO[n.estado]}</Text>
                  </View>
                </View>
                <Text style={styles.sub}>
                  {n.etiqueta_id || 'RUC'} {n.ruc || 'sin registrar'}{n.datos_pendientes?.length > 0 ? ' (no válido)' : ''}
                  {n.creado ? ` · desde ${fecha(n.creado)}` : ''}
                </Text>
                <Text style={styles.sub} numberOfLines={1}>
                  {n.admin_nombre || 'Administrador'}{n.admin_email ? ` · ${n.admin_email}` : ''}{n.usuarios ? ` · ${n.usuarios} usuario(s)` : ''}
                </Text>

                {/* Contacto y ubicación */}
                <View style={styles.contacto}>
                  <TouchableOpacity style={styles.contactoBtn} onPress={() => whatsapp(n.celular)} disabled={!n.celular}>
                    <Ionicons name="logo-whatsapp" size={moderateScale(16)} color={n.celular ? Colors.secondary : Colors.gray400} />
                    <Text style={styles.contactoTxt}>{n.celular || 'Sin celular'}</Text>
                  </TouchableOpacity>
                  <TouchableOpacity style={styles.contactoBtn} onPress={() => correo(n.admin_email, `CaseritoAI — ${n.nombre}`)} disabled={!n.admin_email}>
                    <Ionicons name="mail-outline" size={moderateScale(16)} color={n.admin_email ? Colors.primary : Colors.gray400} />
                    <Text style={styles.contactoTxt}>Correo</Text>
                  </TouchableOpacity>
                  <TouchableOpacity style={styles.contactoBtn} onPress={() => ubicar(n)}>
                    <Ionicons name="location-outline" size={moderateScale(16)} color={Colors.primary} />
                    <Text style={styles.contactoTxt} numberOfLines={1}>{n.direccion ? 'Ubicar' : 'Buscar en mapa'}</Text>
                  </TouchableOpacity>
                </View>
                {n.direccion ? <Text style={styles.sub}>📍 {n.direccion}</Text> : null}
                <TouchableOpacity style={[styles.contactoBtn, { alignSelf: 'flex-start', marginTop: Spacing.xs }]}
                  onPress={() => enviarEnlacePago(n)}>
                  <Ionicons name="card-outline" size={moderateScale(16)} color={Colors.secondary} />
                  <Text style={styles.contactoTxt}>Enviar enlace de pago</Text>
                </TouchableOpacity>

                {/* Solicitudes */}
                {n.solicitud_pendiente && (
                  <View style={styles.solicitudBox}>
                    <Ionicons name="time-outline" size={moderateScale(14)} color={Colors.warning} />
                    <View style={{ flex: 1 }}>
                      <Text style={styles.solicitudTexto}>
                        Pidió el plan {n.solicitud_plan || `de ${n.solicitud_dispositivos} dispositivo(s)`} {hace(n.solicitud_fecha)}
                      </Text>
                      {n.solicitud_email ? (
                        <TouchableOpacity onPress={() => correo(n.solicitud_email, `Tu plan de CaseritoAI — ${n.nombre}`)}>
                          <Text style={styles.enlace}>Responder a {n.solicitud_email}</Text>
                        </TouchableOpacity>
                      ) : null}
                    </View>
                  </View>
                )}
                {pideDocs && (
                  <View style={styles.solicitudBox}>
                    <Ionicons name="scan-outline" size={moderateScale(14)} color={Colors.warning} />
                    <View style={{ flex: 1 }}>
                      <Text style={styles.solicitudTexto}>Pidió la lectura de boletas/facturas (foto o PDF) {hace(n.lectura_documentos_solicitada)}</Text>
                      {n.lectura_documentos_mensaje ? <Text style={styles.solicitudTexto}>«{n.lectura_documentos_mensaje}»</Text> : null}
                      {n.lectura_documentos_solicitante ? (
                        <TouchableOpacity onPress={() => correo(n.lectura_documentos_solicitante, `Lectura de documentos — ${n.nombre}`)}>
                          <Text style={styles.enlace}>Responder a {n.lectura_documentos_solicitante}</Text>
                        </TouchableOpacity>
                      ) : null}
                    </View>
                  </View>
                )}

                {/* Plan */}
                <Text style={styles.seccion}>Plan</Text>
                {n.estado === 'TRIAL' ? (
                  <View style={styles.filaInfo}>
                    <Text style={styles.infoLabel}>Prueba gratuita</Text>
                    <Text style={styles.infoValor}>
                      {n.dias_trial_restantes} días restantes{n.prueba ? ` · hasta ${fecha(n.prueba.fin)}` : ''}{n.prueba?.premio_aplicado ? ' · ganó +7' : ''}
                    </Text>
                  </View>
                ) : plan ? (
                  <>
                    <View style={styles.filaInfo}><Text style={styles.infoLabel}>Contrató</Text>
                      <Text style={styles.infoValor}>{plan.nombre || '—'}{plan.precio_cents != null ? ` · S/${(plan.precio_cents / 100).toFixed(2)}` : ''}{plan.duracion_dias ? ` / ${plan.duracion_dias} días` : ''}</Text></View>
                    <View style={styles.filaInfo}><Text style={styles.infoLabel}>Incluye</Text>
                      <Text style={styles.infoValor}>{plan.dispositivos ?? n.max_dispositivos} dispositivo(s) · {plan.minutos_voz_mes ?? 0} min de voz/mes</Text></View>
                    <View style={styles.filaInfo}><Text style={styles.infoLabel}>Vigencia</Text>
                      <Text style={styles.infoValor}>{fecha(plan.inicio)} → {fecha(plan.vence)}</Text></View>
                  </>
                ) : (
                  <View style={styles.filaInfo}><Text style={styles.infoLabel}>Plan</Text><Text style={styles.infoValor}>Sin plan pagado</Text></View>
                )}
                {n.ultimo_pago_monto_cents != null && (
                  <View style={styles.filaInfo}><Text style={styles.infoLabel}>Último pago</Text>
                    <Text style={styles.infoValor}>S/{(n.ultimo_pago_monto_cents / 100).toFixed(2)} · {hace(n.ultimo_pago_fecha)}</Text></View>
                )}

                {/* Uso e IA (resumen) */}
                <Text style={styles.seccion}>Uso este mes</Text>
                <View style={styles.filaInfo}><Text style={styles.infoLabel}>Última actividad</Text>
                  <Text style={styles.infoValor}>{uso?.ultima_actividad ? `${hace(uso.ultima_actividad)} (${format(new Date(uso.ultima_actividad), "d MMM, HH:mm", { locale: es })})` : 'nunca'}</Text></View>
                <View style={styles.filaInfo}><Text style={styles.infoLabel}>Último inicio de sesión</Text>
                  <Text style={styles.infoValor}>{uso?.ultimo_login ? format(new Date(uso.ultimo_login), "d MMM yyyy, HH:mm", { locale: es }) : '—'}</Text></View>
                <View style={styles.filaInfo}><Text style={styles.infoLabel}>Tiempo en la app (30 días)</Text>
                  <Text style={styles.infoValor}>
                    {uso?.minutos_30d ? `${horas(uso.minutos_30d)} · ${uso.dias_activos_30d} día(s) activos` : `Aún sin datos (se mide desde ${uso?.medido_desde ? fecha(uso.medido_desde) : 'hoy'})`}
                  </Text></View>
                <View style={styles.filaInfo}><Text style={styles.infoLabel}>Ventas del mes</Text>
                  <Text style={styles.infoValor}>{uso?.ventas_mes || 0} · S/{(uso?.ventas_mes_total || 0).toFixed(2)}</Text></View>
                <Text style={styles.seccion}>Inteligencia artificial</Text>
                <View style={styles.filaInfo}><Text style={styles.infoLabel}>Voz este mes</Text>
                  <Text style={styles.infoValor}>{ia?.minutos_voz || 0} min · {ia?.llamadas || 0} usos</Text></View>
                <View style={styles.filaInfo}><Text style={styles.infoLabel}>Tokens este mes</Text>
                  <Text style={styles.infoValor}>
                    {miles((ia?.tokens_entrada || 0) + (ia?.tokens_salida || 0))} ({miles(ia?.tokens_entrada || 0)} entrada + {miles(ia?.tokens_salida || 0)} salida)
                  </Text></View>
                <View style={styles.filaInfo}><Text style={styles.infoLabel}>Costo este mes</Text>
                  <Text style={styles.infoValor}>{usd(ia?.costo_usd || 0)}{ia?.costo_global_usd ? ` · ${usd(ia.costo_global_usd)} con tu clave` : ''}</Text></View>
                <View style={styles.filaInfo}><Text style={styles.infoLabel}>Costo total (desde el inicio)</Text>
                  <Text style={[styles.infoValor, { fontWeight: '700' }]}>{usd(ia?.costo_total_usd || 0)}</Text></View>

                <TouchableOpacity onPress={() => setAbiertos((a) => ({ ...a, [n.negocio_id]: !abierto }))}>
                  <Text style={[styles.enlace, { marginTop: 6 }]}>{abierto ? '▲ Menos detalle' : '▼ Más detalle (clave de IA, dispositivos, documentos)'}</Text>
                </TouchableOpacity>
                {abierto && (
                  <>
                    <View style={styles.filaInfo}><Text style={styles.infoLabel}>Clave de IA que usa</Text>
                      <Text style={styles.infoValor}>{n.openai_api_key_configurada ? 'Propia del negocio' : 'Global de CaseritoAI (tuya)'}</Text></View>
                    <View style={styles.filaInfo}><Text style={styles.infoLabel}>Tokens y costo históricos</Text>
                      <Text style={styles.infoValor}>{miles((ia?.tokens_total_entrada || 0) + (ia?.tokens_total_salida || 0))} tokens · {usd(ia?.costo_total_usd || 0)}</Text></View>
                    <View style={styles.filaInfo}><Text style={styles.infoLabel}>Dispositivos permitidos</Text>
                      <Text style={styles.infoValor}>{n.max_dispositivos}</Text></View>
                    <View style={styles.filaInfo}><Text style={styles.infoLabel}>Lectura de documentos</Text>
                      <Text style={[styles.infoValor, pideDocs ? { color: Colors.warning } : null]}>
                        {n.lectura_documentos_activa ? `${n.lectura_documentos_usados}/${n.lectura_documentos_cupo} este mes` : pideDocs ? 'Solicitado' : 'No contratado'}
                      </Text></View>
                  </>
                )}

                <View style={styles.acciones}>
                  <TouchableOpacity style={[styles.accionBtn, { backgroundColor: Colors.secondary }]} onPress={() => abrirPago(n)}>
                    <Ionicons name="cash-outline" size={moderateScale(16)} color={Colors.white} />
                    <Text style={styles.accionTexto}>Confirmar pago</Text>
                  </TouchableOpacity>
                  <TouchableOpacity
                    style={[styles.accionBtn, { backgroundColor: pideDocs ? Colors.warning : Colors.primary }]}
                    onPress={() => abrirDocumentos(n)}
                  >
                    <Ionicons name="scan-outline" size={moderateScale(16)} color={Colors.white} />
                    <Text style={styles.accionTexto}>Lectura docs</Text>
                  </TouchableOpacity>
                  <TouchableOpacity style={[styles.accionBtn, { backgroundColor: Colors.textSecondary }]} onPress={() => abrirKey(n)}>
                    <Ionicons name="key-outline" size={moderateScale(16)} color={Colors.white} />
                    <Text style={styles.accionTexto}>Clave IA</Text>
                  </TouchableOpacity>
                  <TouchableOpacity
                    style={[styles.accionBtn, { backgroundColor: n.datos_pendientes?.length > 0 ? Colors.warning : Colors.gray400 }]}
                    onPress={() => abrirIdentificacion(n)}
                  >
                    <Ionicons name="document-text-outline" size={moderateScale(16)} color={Colors.white} />
                    <Text style={styles.accionTexto}>Corregir RUC</Text>
                  </TouchableOpacity>
                </View>
              </View>
              );
            })
          )}
        </ScrollView>
      )}

      {/* Modal: confirmar pago manual */}
      <Modal visible={pagoVisible} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => setPagoVisible(false)}>
        <SafeAreaView style={styles.modalSafe} edges={['top']}>
          <View style={styles.modalHeader}>
            <TouchableOpacity onPress={() => setPagoVisible(false)}>
              <Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} />
            </TouchableOpacity>
            <Text style={styles.modalTitle}>Confirmar pago</Text>
            <TouchableOpacity onPress={confirmarPago} disabled={guardandoPago}>
              <Text style={[styles.modalGuardar, guardandoPago && { opacity: 0.4 }]}>
                {guardandoPago ? 'Guardando...' : 'Activar'}
              </Text>
            </TouchableOpacity>
          </View>
          <ScrollView contentContainerStyle={styles.modalBody} keyboardShouldPersistTaps="handled">
            <Text style={styles.modalNegocio}>{pagoTarget?.nombre}</Text>

            <Text style={styles.inputLabel}>Plan (dispositivos)</Text>
            <View style={styles.chipsRow}>
              {DISPOSITIVOS_OPCIONES.map((d) => (
                <TouchableOpacity
                  key={d}
                  style={[styles.chip, pagoDispositivos === d && styles.chipActivo]}
                  onPress={() => setPagoDispositivos(d)}
                >
                  <Text style={[styles.chipTexto, pagoDispositivos === d && styles.chipTextoActivo]}>{d}</Text>
                </TouchableOpacity>
              ))}
            </View>

            <Text style={styles.inputLabel}>Monto real depositado (S/)</Text>
            <TextInput
              style={styles.input}
              value={pagoMontoSoles}
              onChangeText={(v) => setPagoMontoSoles(soloDecimal(v))}
              placeholder="39.90"
              placeholderTextColor={Colors.gray400}
              keyboardType="decimal-pad"
            />

            <Text style={styles.inputLabel}>Días de duración del plan</Text>
            <TextInput
              style={styles.input}
              value={pagoDias}
              onChangeText={(v) => setPagoDias(v.replace(/\D/g, ''))}
              keyboardType="number-pad"
            />
          </ScrollView>
        </SafeAreaView>
      </Modal>

      {/* Modal: clave OpenAI por negocio */}
      <Modal visible={keyVisible} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => setKeyVisible(false)}>
        <SafeAreaView style={styles.modalSafe} edges={['top']}>
          <View style={styles.modalHeader}>
            <TouchableOpacity onPress={() => setKeyVisible(false)}>
              <Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} />
            </TouchableOpacity>
            <Text style={styles.modalTitle}>Clave OpenAI</Text>
            <TouchableOpacity onPress={guardarKey} disabled={guardandoKey}>
              <Text style={[styles.modalGuardar, guardandoKey && { opacity: 0.4 }]}>
                {guardandoKey ? 'Guardando...' : 'Guardar'}
              </Text>
            </TouchableOpacity>
          </View>
          <ScrollView contentContainerStyle={styles.modalBody} keyboardShouldPersistTaps="handled">
            <Text style={styles.modalNegocio}>{keyTarget?.nombre}</Text>
            <Text style={styles.ayuda}>
              Solo tú puedes ver y editar esto. Déjalo vacío para que el negocio use la
              clave global de la plataforma en vez de una propia.
            </Text>
            <Text style={styles.inputLabel}>Clave OpenAI del negocio</Text>
            <TextInput
              style={styles.input}
              value={keyValor}
              onChangeText={setKeyValor}
              placeholder={keyTarget?.openai_api_key_configurada ? '•••••••• (ya tiene una configurada)' : 'sk-...'}
              placeholderTextColor={Colors.gray400}
              autoCapitalize="none"
              autoCorrect={false}
              secureTextEntry
            />
          </ScrollView>
        </SafeAreaView>
      </Modal>

      {/* [v2.1] Modal: corregir país y RUC/RUT/NIT del negocio */}
      <Modal visible={!!idTarget} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => setIdTarget(null)}>
        <SafeAreaView style={styles.modalSafe} edges={['top']}>
          <View style={styles.modalHeader}>
            <TouchableOpacity onPress={() => setIdTarget(null)}>
              <Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} />
            </TouchableOpacity>
            <Text style={styles.modalTitle}>Identificación fiscal</Text>
            <TouchableOpacity onPress={guardarIdentificacion} disabled={guardandoId}>
              <Text style={[styles.modalGuardar, guardandoId && { opacity: 0.4 }]}>
                {guardandoId ? 'Guardando...' : 'Guardar'}
              </Text>
            </TouchableOpacity>
          </View>
          <ScrollView contentContainerStyle={styles.modalBody} keyboardShouldPersistTaps="handled">
            <Text style={styles.modalNegocio}>{idTarget?.nombre}</Text>
            <Text style={styles.ayuda}>
              Se valida igual que en el registro y no puede repetirse con otro negocio.
            </Text>
            <Text style={styles.inputLabel}>
              {etiquetaId(idPais)}{tipoRuc(idValor, idPais) ? ` · ${tipoRuc(idValor, idPais)}` : ''}
            </Text>
            <TextInput
              style={styles.input}
              value={idValor}
              onChangeText={(v) => { setIdValor(v); setIdError(undefined); }}
              placeholder={PAISES.find((p) => p.codigo === idPais)?.ejemplo}
              placeholderTextColor={Colors.gray400}
              autoCapitalize="characters"
              autoCorrect={false}
              maxLength={20}
            />
            {idError ? <Text style={{ color: Colors.danger, marginTop: Spacing.xs }}>{idError}</Text> : null}
          </ScrollView>
        </SafeAreaView>
      </Modal>

      {/* [v2.2] Modal: servicio adicional de lectura de boletas/facturas */}
      <Modal visible={!!docTarget} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => setDocTarget(null)}>
        <SafeAreaView style={styles.modalSafe} edges={['top']}>
          <View style={styles.modalHeader}>
            <TouchableOpacity onPress={() => setDocTarget(null)}>
              <Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} />
            </TouchableOpacity>
            <Text style={styles.modalTitle}>Lectura de documentos</Text>
            <TouchableOpacity onPress={guardarDocumentos} disabled={guardandoDoc}>
              <Text style={[styles.modalGuardar, guardandoDoc && { opacity: 0.4 }]}>{guardandoDoc ? 'Guardando...' : 'Guardar'}</Text>
            </TouchableOpacity>
          </View>
          <ScrollView contentContainerStyle={styles.modalBody} keyboardShouldPersistTaps="handled">
            <Text style={styles.modalNegocio}>{docTarget?.nombre}</Text>
            <Text style={styles.ayuda}>
              Servicio adicional fuera del plan: leer boletas y facturas desde una foto o un PDF con IA. El XML
              electrónico siempre es gratis. Cobra el servicio por tu cuenta y actívalo aquí.
              {docTarget?.lectura_documentos_solicitada ? `\n\nLo solicitó el ${new Date(docTarget.lectura_documentos_solicitada).toLocaleDateString('es-PE')}.` : ''}
            </Text>
            <View style={[styles.filaInfo, { marginTop: Spacing.md }]}>
              <Text style={styles.inputLabel}>Servicio activo</Text>
              <Switch value={docActiva} onValueChange={setDocActiva} />
            </View>
            <Text style={styles.inputLabel}>Documentos al mes</Text>
            <TextInput style={styles.input} value={docCupo} onChangeText={(v) => setDocCupo(soloEntero(v))} keyboardType="number-pad"
              placeholder="50" placeholderTextColor={Colors.gray400} />
            {docTarget?.lectura_documentos_activa ? <Text style={styles.ayuda}>Usados este mes: {docTarget.lectura_documentos_usados}</Text> : null}
          </ScrollView>
        </SafeAreaView>
      </Modal>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  title: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  bloqueado: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: Spacing.sm, paddingHorizontal: Spacing.xl },
  bloqueadoTexto: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center' },
  scroll: { padding: Spacing.base, paddingBottom: Spacing.xl * 2 },
  avisoBox: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.sm, backgroundColor: Colors.warningLight, borderRadius: Radius.md, padding: Spacing.md, marginBottom: Spacing.base },
  avisoTexto: { flex: 1, fontSize: Typography.xs, color: Colors.textPrimary, lineHeight: moderateScale(17) },
  vacioTexto: { textAlign: 'center', color: Colors.textSecondary, marginTop: Spacing.xl, fontSize: Typography.sm },
  card: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, marginBottom: Spacing.md, borderWidth: 1, borderColor: Colors.border, ...Shadow.sm },
  cardHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: Spacing.sm },
  nombre: { flex: 1, fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary },
  badge: { paddingHorizontal: Spacing.sm, paddingVertical: 2, borderRadius: Radius.full },
  badgeTexto: { fontSize: Typography.xs, fontWeight: Typography.semibold },
  sub: { fontSize: Typography.xs, color: Colors.textSecondary, marginTop: 2 },
  filaInfo: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingVertical: 3 },
  infoLabel: { fontSize: Typography.xs, color: Colors.textSecondary },
  infoValor: { fontSize: Typography.xs, color: Colors.textPrimary, fontWeight: Typography.medium },
  solicitudBox: { flexDirection: 'row', alignItems: 'flex-start', gap: 6, backgroundColor: Colors.warningLight, borderRadius: Radius.sm, padding: Spacing.sm, marginTop: Spacing.sm },
  solicitudTexto: { fontSize: Typography.xs, color: Colors.warning, fontWeight: Typography.medium },
  acciones: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm, marginTop: Spacing.md },
  accionBtn: { flexGrow: 1, flexBasis: '45%', flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, paddingVertical: Spacing.sm, borderRadius: Radius.md },
  resumen: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, marginBottom: Spacing.md, borderWidth: 1, borderColor: Colors.border, gap: 6 },
  resumenFila: { flexDirection: 'row', justifyContent: 'space-between' },
  resumenItem: { alignItems: 'center', flex: 1 },
  resumenNum: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  resumenTxt: { fontSize: Typography.xs, color: Colors.textSecondary },
  resumenLinea: { fontSize: Typography.xs, color: Colors.textSecondary, lineHeight: moderateScale(17) },
  buscador: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, backgroundColor: Colors.white, borderRadius: Radius.md,
              borderWidth: 1, borderColor: Colors.border, paddingHorizontal: Spacing.sm, marginBottom: Spacing.sm },
  buscadorInput: { flex: 1, paddingVertical: 10, fontSize: Typography.sm, color: Colors.textPrimary },
  filtros: { gap: Spacing.sm, paddingBottom: Spacing.md },
  filtro: { borderWidth: 1, borderColor: Colors.border, borderRadius: 999, paddingHorizontal: Spacing.md, paddingVertical: 6, backgroundColor: Colors.white },
  filtroActivo: { backgroundColor: Colors.primary, borderColor: Colors.primary },
  filtroTexto: { fontSize: Typography.xs, color: Colors.textPrimary, fontWeight: Typography.medium },
  filtroTextoActivo: { color: Colors.white },
  contacto: { flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.sm },
  contactoBtn: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 4, borderWidth: 1, borderColor: Colors.border,
                 borderRadius: Radius.md, paddingVertical: 6, paddingHorizontal: 4 },
  contactoTxt: { fontSize: Typography.xs, color: Colors.textPrimary, flexShrink: 1 },
  seccion: { fontSize: Typography.xs, fontWeight: Typography.bold, color: Colors.textPrimary, marginTop: Spacing.sm, marginBottom: 2, textTransform: 'uppercase', letterSpacing: 0.5 },
  enlace: { fontSize: Typography.xs, color: Colors.primary, fontWeight: Typography.semibold },
  accionTexto: { fontSize: Typography.xs, color: Colors.white, fontWeight: Typography.semibold },
  // Modal
  modalSafe: { flex: 1, backgroundColor: Colors.background },
  modalHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: Spacing.base, borderBottomWidth: 1, borderBottomColor: Colors.border },
  modalTitle: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  modalGuardar: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.primary },
  modalBody: { padding: Spacing.base, gap: Spacing.xs },
  modalNegocio: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary, marginBottom: Spacing.sm },
  ayuda: { fontSize: Typography.xs, color: Colors.textSecondary, marginBottom: Spacing.sm, lineHeight: moderateScale(16) },
  inputLabel: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textSecondary, marginTop: Spacing.md, marginBottom: Spacing.xs },
  input: { backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.lg, paddingHorizontal: Spacing.md, paddingVertical: Spacing.md, fontSize: Typography.base, color: Colors.textPrimary },
  chipsRow: { flexDirection: 'row', gap: Spacing.sm },
  chip: { paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm, borderRadius: Radius.full, borderWidth: 1, borderColor: Colors.border, backgroundColor: Colors.white },
  chipActivo: { backgroundColor: Colors.primary, borderColor: Colors.primary },
  chipTexto: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textPrimary },
  chipTextoActivo: { color: Colors.white },
});
