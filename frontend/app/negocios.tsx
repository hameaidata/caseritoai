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
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  ActivityIndicator, TextInput, Modal, RefreshControl, Switch,
} from 'react-native';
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
import { SelectorPais } from '../src/components/common/SelectorPais';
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
}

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
          ) : (
            negocios.map((n) => (
              <View key={n.negocio_id} style={styles.card}>
                <View style={styles.cardHeader}>
                  <Text style={styles.nombre} numberOfLines={1}>{n.nombre}</Text>
                  <View style={[styles.badge, { backgroundColor: COLOR_ESTADO[n.estado] + '20' }]}>
                    <Text style={[styles.badgeTexto, { color: COLOR_ESTADO[n.estado] }]}>
                      {LABEL_ESTADO[n.estado]}
                    </Text>
                  </View>
                </View>
                {n.celular ? <Text style={styles.sub}>{n.celular}</Text> : null}

                <View style={styles.filaInfo}>
                  <Text style={styles.infoLabel}>Plan</Text>
                  <Text style={styles.infoValor}>{n.plan_nombre || '—'}</Text>
                </View>
                <View style={styles.filaInfo}>
                  <Text style={styles.infoLabel}>Dispositivos</Text>
                  <Text style={styles.infoValor}>{n.max_dispositivos}</Text>
                </View>
                <View style={styles.filaInfo}>
                  <Text style={styles.infoLabel}>
                    {n.estado === 'TRIAL' ? 'Días de prueba restantes' : 'Vence'}
                  </Text>
                  <Text style={styles.infoValor}>
                    {n.estado === 'TRIAL'
                      ? `${n.dias_trial_restantes} días`
                      : n.fecha_vencimiento
                        ? format(new Date(n.fecha_vencimiento), "d MMM yyyy", { locale: es })
                        : '—'}
                  </Text>
                </View>
                <View style={styles.filaInfo}>
                  <Text style={styles.infoLabel}>{n.etiqueta_id || 'RUC'} · {n.pais || 'PE'}</Text>
                  <Text style={[styles.infoValor, n.datos_pendientes?.length > 0 && { color: Colors.danger }]}>
                    {n.ruc ? `${n.ruc}${n.datos_pendientes?.length > 0 ? ' (no válido)' : ''}` : 'Falta registrar'}
                  </Text>
                </View>
                <View style={styles.filaInfo}>
                  <Text style={styles.infoLabel}>Lectura de documentos</Text>
                  <Text style={[styles.infoValor, n.lectura_documentos_solicitada && !n.lectura_documentos_activa ? { color: Colors.warning } : null]}>
                    {n.lectura_documentos_activa
                      ? `${n.lectura_documentos_usados}/${n.lectura_documentos_cupo} este mes`
                      : n.lectura_documentos_solicitada ? 'Solicitado' : 'No contratado'}
                  </Text>
                </View>
                <View style={styles.filaInfo}>
                  <Text style={styles.infoLabel}>Clave OpenAI propia</Text>
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
                    <Ionicons
                      name={n.openai_api_key_configurada ? 'checkmark-circle' : 'close-circle-outline'}
                      size={moderateScale(14)}
                      color={n.openai_api_key_configurada ? Colors.secondary : Colors.gray400}
                    />
                    <Text style={styles.infoValor}>{n.openai_api_key_configurada ? 'Sí' : 'No (usa la global)'}</Text>
                  </View>
                </View>
                {n.ultimo_pago_monto_cents != null && (
                  <View style={styles.filaInfo}>
                    <Text style={styles.infoLabel}>Último pago</Text>
                    <Text style={styles.infoValor}>
                      S/{(n.ultimo_pago_monto_cents / 100).toFixed(2)}
                      {n.ultimo_pago_fecha ? ` · ${formatDistanceToNow(new Date(n.ultimo_pago_fecha), { locale: es, addSuffix: true })}` : ''}
                    </Text>
                  </View>
                )}

                {n.solicitud_pendiente && (
                  <View style={styles.solicitudBox}>
                    <Ionicons name="time-outline" size={moderateScale(14)} color={Colors.warning} />
                    <Text style={styles.solicitudTexto}>
                      Pidió el plan de {n.solicitud_dispositivos} dispositivo(s)
                      {n.solicitud_fecha ? ` ${formatDistanceToNow(new Date(n.solicitud_fecha), { locale: es, addSuffix: true })}` : ''}
                    </Text>
                  </View>
                )}

                <View style={styles.acciones}>
                  <TouchableOpacity style={[styles.accionBtn, { backgroundColor: Colors.secondary }]} onPress={() => abrirPago(n)}>
                    <Ionicons name="cash-outline" size={moderateScale(16)} color={Colors.white} />
                    <Text style={styles.accionTexto}>Confirmar pago</Text>
                  </TouchableOpacity>
                  <TouchableOpacity style={[styles.accionBtn, { backgroundColor: Colors.textSecondary }]} onPress={() => abrirKey(n)}>
                    <Ionicons name="key-outline" size={moderateScale(16)} color={Colors.white} />
                    <Text style={styles.accionTexto}>Clave OpenAI</Text>
                  </TouchableOpacity>
                  <TouchableOpacity
                    style={[styles.accionBtn, { backgroundColor: n.datos_pendientes?.length > 0 ? Colors.warning : Colors.gray400 }]}
                    onPress={() => abrirIdentificacion(n)}
                  >
                    <Ionicons name="document-text-outline" size={moderateScale(16)} color={Colors.white} />
                    <Text style={styles.accionTexto}>Corregir {n.etiqueta_id || 'RUC'}</Text>
                  </TouchableOpacity>
                  <TouchableOpacity
                    style={[styles.accionBtn, { backgroundColor: n.lectura_documentos_solicitada && !n.lectura_documentos_activa ? Colors.warning : Colors.primary }]}
                    onPress={() => abrirDocumentos(n)}
                  >
                    <Ionicons name="scan-outline" size={moderateScale(16)} color={Colors.white} />
                    <Text style={styles.accionTexto}>Lectura docs</Text>
                  </TouchableOpacity>
                </View>
              </View>
            ))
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
              Se valida igual que en el registro y no puede repetirse con otro negocio del mismo país.
            </Text>
            <Text style={styles.inputLabel}>País</Text>
            <SelectorPais valor={idPais} onCambiar={(p) => { setIdPais(p); setIdError(undefined); }} />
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
  sub: { fontSize: Typography.xs, color: Colors.textSecondary, marginTop: 2, marginBottom: Spacing.sm },
  filaInfo: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingVertical: 3 },
  infoLabel: { fontSize: Typography.xs, color: Colors.textSecondary },
  infoValor: { fontSize: Typography.xs, color: Colors.textPrimary, fontWeight: Typography.medium },
  solicitudBox: { flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: Colors.warningLight, borderRadius: Radius.sm, padding: Spacing.sm, marginTop: Spacing.sm },
  solicitudTexto: { flex: 1, fontSize: Typography.xs, color: Colors.warning, fontWeight: Typography.medium },
  acciones: { flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.md },
  accionBtn: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, paddingVertical: Spacing.sm, borderRadius: Radius.md },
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
