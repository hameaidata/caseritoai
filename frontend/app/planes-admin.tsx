/**
 * [v2.1] Planes, cobro Culqi e IA — solo para el dueño de CaseritoAI (superadmin).
 *
 * Pestañas:
 *  - Planes: precio, dispositivos, días, minutos de voz al mes, cuenta Culqi,
 *    activo/oculto, destacado y orden. Los cambios aplican a nuevas compras y
 *    renovaciones; quien ya pagó conserva lo suyo hasta renovar.
 *  - Culqi: cuentas a las que entra el dinero. La clave secreta nunca vuelve
 *    completa; para cambiarla se escribe una nueva.
 *  - IA: modelos de OpenAI en uso, su precio (para calcular costos) y el plan
 *    que se activa completo en la prueba gratuita.
 *  - Rentabilidad: por negocio, minutos de voz, costo de IA, lo cobrado y el
 *    margen tras la IA en el mes.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity, TextInput, Switch,
  ActivityIndicator, Modal, KeyboardAvoidingView, Platform, Alert, Share,
} from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { planesAdminApi } from '../src/services/api';
import { useAuthStore } from '../src/store/authStore';
import { mensajeErrorApi } from '../src/utils/mensajeErrorApi';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../src/theme';
import { soloDecimal, soloEntero } from '../src/utils/numeros';

type Pestana = 'planes' | 'culqi' | 'ia' | 'rentabilidad';

const soles = (cents: number) => `S/${(cents / 100).toFixed(2)}`;
const entero = (v: string) => (v.trim() === '' ? undefined : parseInt(v.replace(/\D/g, ''), 10));
const centavos = (v: string) => {
  const n = parseFloat(v.replace(',', '.'));
  return Number.isFinite(n) ? Math.round(n * 100) : undefined;
};
const decimal = (v: string) => {
  const n = parseFloat(v.replace(',', '.'));
  return Number.isFinite(n) ? n : undefined;
};

export default function PlanesAdminScreen() {
  const router = useRouter();
  const { usuario } = useAuthStore();
  const [tab, setTab] = useState<Pestana>('planes');
  const [cargando, setCargando] = useState(true);
  const [planes, setPlanes] = useState<any[]>([]);
  const [cuentas, setCuentas] = useState<any[]>([]);
  const [modelos, setModelos] = useState<any[]>([]);
  const [ia, setIa] = useState<any>(null);
  const [consumo, setConsumo] = useState<any>(null);
  const [tipoCambio, setTipoCambio] = useState('3.48');
  const [editPlan, setEditPlan] = useState<any | null>(null);
  const [editCuenta, setEditCuenta] = useState<any | null>(null);
  const [editModelo, setEditModelo] = useState<any | null>(null);
  const [editParametros, setEditParametros] = useState(false);
  const [webhook, setWebhook] = useState<{ url: string; evento: string } | null>(null);

  const cargar = useCallback(async () => {
    try {
      const [p, c, m, i] = await Promise.all([
        planesAdminApi.planes(), planesAdminApi.cuentas(), planesAdminApi.modelos(), planesAdminApi.ia(),
      ]);
      setPlanes(p.data); setCuentas(c.data); setModelos(m.data); setIa(i.data);
    } catch (e: any) {
      Toast.show({ type: 'error', text1: 'No se pudo cargar', text2: mensajeErrorApi(e, '') });
    } finally {
      setCargando(false);
    }
  }, []);

  const cargarConsumo = useCallback(async () => {
    try {
      const r = await planesAdminApi.consumo({ tipo_cambio: decimal(tipoCambio) ?? 3.48 });
      setConsumo(r.data);
    } catch (e: any) {
      Toast.show({ type: 'error', text1: 'No se pudo cargar la rentabilidad', text2: mensajeErrorApi(e, '') });
    }
  }, [tipoCambio]);

  useEffect(() => { cargar(); }, [cargar]);
  useEffect(() => {
    if (tab === 'culqi' && !webhook) planesAdminApi.webhookCulqi().then((r) => setWebhook(r.data)).catch(() => {});
  }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (tab === 'rentabilidad') cargarConsumo(); }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!usuario?.es_superadmin) {
    return (
      <SafeAreaView style={s.safe}>
        <View style={s.centro}><Text style={s.sub}>No tienes acceso a esta pantalla</Text></View>
      </SafeAreaView>
    );
  }

  const guardarIa = async (cambios: any) => {
    try {
      const r = await planesAdminApi.editarIa(cambios);
      setIa(r.data);
      Toast.show({ type: 'success', text1: 'Guardado' });
    } catch (e: any) {
      Toast.show({ type: 'error', text1: 'No se pudo guardar', text2: mensajeErrorApi(e, '') });
    }
  };

  const elegirModelo = (tipo: 'transcripcion' | 'texto') => {
    const opciones = modelos.filter((m) => m.tipo === tipo);
    const campo = tipo === 'transcripcion' ? 'modelo_transcripcion' : 'modelo_interpretacion';
    Alert.alert(
      tipo === 'transcripcion' ? 'Modelo de transcripción' : 'Modelo de interpretación',
      'Antes de cambiarlo, pruébalo con: python infra/scripts/probar_openai.py --voz',
      [...opciones.map((m) => ({ text: m.modelo, onPress: () => guardarIa({ [campo]: m.modelo }) })),
       { text: 'Cancelar', style: 'cancel' as const }],
    );
  };

  const elegirPlanPrueba = () => {
    Alert.alert('Plan de la prueba gratuita', 'Define cuántos celulares puede usar el negocio en la prueba. La voz es ilimitada durante la prueba.',
      [...planes.filter((p) => p.activo).map((p) => ({ text: p.nombre, onPress: () => guardarIa({ trial_plan_id: p.id }) })),
       { text: 'Cancelar', style: 'cancel' as const }]);
  };

  return (
    <SafeAreaView style={s.safe} edges={['top']}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => router.back()}>
          <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <Text style={s.title}>Planes, Culqi e IA</Text>
        <View style={{ width: moderateScale(22) }} />
      </View>

      <View style={s.tabs}>
        {([['planes', 'Planes'], ['culqi', 'Culqi'], ['ia', 'IA'], ['rentabilidad', 'Rentabilidad']] as [Pestana, string][]).map(([k, t]) => (
          <TouchableOpacity key={k} style={[s.tab, tab === k && s.tabActiva]} onPress={() => setTab(k)}>
            <Text style={[s.tabTexto, tab === k && s.tabTextoActivo]}>{t}</Text>
          </TouchableOpacity>
        ))}
      </View>

      {cargando ? <ActivityIndicator style={{ marginTop: Spacing.xl }} color={Colors.primary} /> : (
        <ScrollView contentContainerStyle={s.scroll}>
          {tab === 'planes' && (
            <>
              <Text style={s.ayuda}>Los cambios aplican a nuevas compras y renovaciones. Quien ya pagó conserva su precio y minutos hasta renovar.</Text>
              <TouchableOpacity style={s.card} onPress={() => setEditParametros(true)}>
                <Text style={s.cardTitulo}>Fórmula de precio automático</Text>
                <Text style={s.sub}>Costos, impuestos y margen con que se calculan los planes marcados "automático".</Text>
              </TouchableOpacity>
              {planes.map((p) => (
                <TouchableOpacity key={p.id} style={[s.card, !p.activo && { opacity: 0.55 }]} onPress={() => setEditPlan({ ...p })}>
                  <View style={s.fila}>
                    <Text style={s.cardTitulo}>{p.nombre}{p.destacado ? '  ★' : ''}</Text>
                    <Text style={s.cardPrecio}>{soles(p.precio_cents)}{p.precio_automatico ? ' · auto' : ''}</Text>
                  </View>
                  <Text style={s.sub}>{p.dispositivos} dispositivo(s) · {p.minutos_voz_mes} min de voz/mes · {p.duracion_dias} días</Text>
                  <Text style={s.sub}>Cobro: {p.cuenta_culqi_nombre} · {p.activo ? 'A la venta' : 'Oculto'}{ia?.trial_plan_id === p.id ? ' · Plan de prueba' : ''}</Text>
                </TouchableOpacity>
              ))}
              <TouchableOpacity style={s.btn} onPress={() => setEditPlan({
                codigo: '', nombre: '', descripcion: '', dispositivos: 1, precio_cents: 3990, duracion_dias: 30,
                minutos_voz_mes: 600, cuenta_culqi_id: cuentas[0]?.id, activo: true, destacado: false, orden: planes.length + 1,
                precio_automatico: true,
              })}>
                <Text style={s.btnTexto}>Nuevo plan</Text>
              </TouchableOpacity>
            </>
          )}

          {tab === 'culqi' && (
            <>
              <Text style={s.ayuda}>El dinero de cada plan entra a la cuenta Culqi elegida en el plan. La clave secreta nunca se muestra completa.</Text>
              {cuentas.map((c) => (
                <TouchableOpacity key={c.id} style={s.card} onPress={() => setEditCuenta({ ...c, secret_key_mask: c.secret_key, secret_key: '' })}>
                  <View style={s.fila}>
                    <Text style={s.cardTitulo}>{c.nombre}</Text>
                    <Text style={[s.etiqueta, { color: c.modo === 'live' ? Colors.secondary : Colors.warning }]}>
                      {c.modo === 'live' ? 'PRODUCCIÓN' : 'PRUEBAS'}
                    </Text>
                  </View>
                  <Text style={s.sub}>Pública: {c.public_key || '—'}</Text>
                  <Text style={[s.sub, !c.secret_configurada && { color: Colors.danger }]}>
                    Secreta: {c.secret_configurada ? c.secret_key : 'FALTA — los pagos no funcionarán'}
                  </Text>
                </TouchableOpacity>
              ))}
              <TouchableOpacity style={s.btn} onPress={() => setEditCuenta({ nombre: '', modo: 'test', public_key: '', secret_key: '', activa: true })}>
                <Text style={s.btnTexto}>Nueva cuenta Culqi</Text>
              </TouchableOpacity>
              {/* [v2.3] Webhook: Culqi avisa cada pago y el plan se activa aunque el cliente cierre la página */}
              {webhook && (
                <View style={s.card}>
                  <Text style={s.cardTitulo}>Webhook de Culqi</Text>
                  <Text style={s.sub}>En CulqiPanel → Eventos, crea uno para «{webhook.evento}» con esta URL (incluye una clave: no la publiques):</Text>
                  <Text style={[s.sub, { color: Colors.textPrimary }]} selectable>{webhook.url}</Text>
                  <TouchableOpacity style={s.btn} onPress={() => Share.share({ message: webhook.url })}>
                    <Text style={s.btnTexto}>Compartir / copiar URL</Text>
                  </TouchableOpacity>
                </View>
              )}
            </>
          )}

          {tab === 'ia' && ia && (
            <>
              <Text style={s.seccion}>Modelos en uso</Text>
              <TouchableOpacity style={s.card} onPress={() => elegirModelo('transcripcion')}>
                <Text style={s.sub}>Transcripción (voz → texto)</Text>
                <Text style={s.cardTitulo}>{ia.modelo_transcripcion}</Text>
              </TouchableOpacity>
              <TouchableOpacity style={s.card} onPress={() => elegirModelo('texto')}>
                <Text style={s.sub}>Interpretación (texto → montos y productos)</Text>
                <Text style={s.cardTitulo}>{ia.modelo_interpretacion}</Text>
              </TouchableOpacity>
              <TouchableOpacity style={s.card} onPress={elegirPlanPrueba}>
                <Text style={s.sub}>Plan de la prueba gratuita ({ia.trial_dias ?? '—'} días, voz ilimitada): define los celulares</Text>
                <Text style={s.cardTitulo}>{planes.find((p) => p.id === ia.trial_plan_id)?.nombre ?? 'Ninguno (usa el tope diario)'}</Text>
              </TouchableOpacity>

              <Text style={s.seccion}>Precios de OpenAI (USD)</Text>
              <Text style={s.ayuda}>Se usan para calcular el costo de cada uso. Actualízalos si OpenAI cambia sus precios.</Text>
              {modelos.map((m) => {
                const apaga = m.se_apaga_el ? new Date(m.se_apaga_el + 'T12:00:00') : null;
                const enUso = m.modelo === ia.modelo_transcripcion || m.modelo === ia.modelo_interpretacion;
                return (
                  <TouchableOpacity key={m.modelo} style={s.card} onPress={() => setEditModelo({ ...m })}>
                    <View style={s.fila}>
                      <Text style={s.cardTitulo}>{m.modelo}{enUso ? '  (en uso)' : ''}</Text>
                      <Text style={s.sub}>{m.tipo === 'transcripcion' ? `$${m.usd_por_minuto}/min` : `$${m.usd_entrada_millon} / $${m.usd_salida_millon} por 1M`}</Text>
                    </View>
                    {apaga && (
                      <Text style={[s.sub, enUso && { color: Colors.danger }]}>
                        OpenAI lo apaga el {apaga.toLocaleDateString('es-PE')}{enUso ? ' — cámbialo antes de esa fecha' : ''}
                      </Text>
                    )}
                    {!!m.nota && !apaga && <Text style={s.sub}>{m.nota}</Text>}
                  </TouchableOpacity>
                );
              })}
            </>
          )}

          {tab === 'rentabilidad' && (
            <>
              <View style={s.fila}>
                <Text style={s.sub}>Tipo de cambio S/ por US$</Text>
                <TextInput style={[s.input, { width: moderateScale(90) }]} value={tipoCambio} onChangeText={(v: string) => setTipoCambio(soloDecimal(v))}
                           keyboardType="decimal-pad" onEndEditing={cargarConsumo} />
              </View>
              {!consumo ? <ActivityIndicator color={Colors.primary} /> : (
                <>
                  <View style={s.card}>
                    <Text style={s.sub}>Mes en curso ({consumo.desde} a {consumo.hasta})</Text>
                    <Text style={s.cardTitulo}>Cobrado S/{consumo.totales.cobrado_soles.toFixed(2)} · IA S/{consumo.totales.costo_ia_soles.toFixed(2)}</Text>
                    <Text style={s.sub}>{consumo.totales.minutos_voz} min de voz · margen tras IA S/{consumo.totales.margen_tras_ia_soles.toFixed(2)}</Text>
                    <Text style={s.ayuda}>No incluye comisión de Culqi, IGV ni servidores: ver la tabla de costos y ganancia.</Text>
                  </View>
                  {consumo.negocios.map((n: any) => (
                    <View key={n.negocio_id} style={s.card}>
                      <View style={s.fila}>
                        <Text style={s.cardTitulo}>{n.negocio}</Text>
                        <Text style={[s.cardPrecio, n.margen_tras_ia_soles < 0 && { color: Colors.danger }]}>
                          S/{n.margen_tras_ia_soles.toFixed(2)}
                        </Text>
                      </View>
                      <Text style={s.sub}>{n.minutos_voz} min · {n.usos} usos · IA S/{n.costo_ia_soles.toFixed(2)} · cobrado S/{n.cobrado_soles.toFixed(2)}</Text>
                    </View>
                  ))}
                  {consumo.negocios.length === 0 && <Text style={s.sub}>Sin consumo ni pagos este mes.</Text>}
                </>
              )}
            </>
          )}
        </ScrollView>
      )}

      {editPlan && (
        <EditorPlan plan={editPlan} cuentas={cuentas} onCerrar={() => setEditPlan(null)} onGuardado={() => { setEditPlan(null); cargar(); }} />
      )}
      {editCuenta && (
        <EditorCuenta cuenta={editCuenta} onCerrar={() => setEditCuenta(null)} onGuardado={() => { setEditCuenta(null); cargar(); }} />
      )}
      {editParametros && (
        <EditorParametros onCerrar={() => setEditParametros(false)} onGuardado={() => { setEditParametros(false); cargar(); }} />
      )}
      {editModelo && (
        <EditorModelo modelo={editModelo} onCerrar={() => setEditModelo(null)} onGuardado={() => { setEditModelo(null); cargar(); }} />
      )}
    </SafeAreaView>
  );
}

// ── Editores ────────────────────────────────────────────────────────────────

function Hoja({ titulo, children, onCerrar, onGuardar, guardando }: any) {
  const insets = useSafeAreaInsets();   // [v2.3] que los botones del celular no tapen Guardar
  return (
    <Modal visible transparent animationType="slide" onRequestClose={onCerrar}>
      <KeyboardAvoidingView style={s.modalFondo} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={[s.modal, { paddingBottom: Spacing.lg + insets.bottom }]}>
          <Text style={s.title}>{titulo}</Text>
          <ScrollView keyboardShouldPersistTaps="handled">{children}</ScrollView>
          <View style={[s.fila, { marginTop: Spacing.md }]}>
            <TouchableOpacity onPress={onCerrar}><Text style={s.enlace}>Cancelar</Text></TouchableOpacity>
            <TouchableOpacity style={[s.btn, { flex: 1, marginLeft: Spacing.md, marginTop: 0 }]} onPress={onGuardar} disabled={guardando}>
              {guardando ? <ActivityIndicator color={Colors.white} /> : <Text style={s.btnTexto}>Guardar</Text>}
            </TouchableOpacity>
          </View>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

function Campo({ label, ...props }: any) {
  return (
    <>
      <Text style={s.label}>{label}</Text>
      <TextInput style={s.input} placeholderTextColor={Colors.textSecondary} autoCorrect={false} {...props} />
    </>
  );
}

function Interruptor({ label, valor, onChange }: any) {
  return (
    <View style={[s.fila, { marginTop: Spacing.sm }]}>
      <Text style={s.label}>{label}</Text>
      <Switch value={valor} onValueChange={onChange} />
    </View>
  );
}

function EditorPlan({ plan, cuentas, onCerrar, onGuardado }: any) {
  const nuevo = !plan.id;
  const [f, setF] = useState({
    codigo: plan.codigo ?? '', nombre: plan.nombre ?? '', descripcion: plan.descripcion ?? '',
    dispositivos: String(plan.dispositivos ?? 1), precio: ((plan.precio_cents ?? 0) / 100).toFixed(2),
    duracion: String(plan.duracion_dias ?? 30), minutos: String(plan.minutos_voz_mes ?? 0),
    cuenta: plan.cuenta_culqi_id ?? cuentas[0]?.id, activo: !!plan.activo, destacado: !!plan.destacado,
    orden: String(plan.orden ?? 0), automatico: !!plan.precio_automatico,
  });
  // [v2.1] Con precio automático, el precio lo calcula la base de datos: se muestra el que saldría.
  const [simulado, setSimulado] = useState<number | null>(null);
  useEffect(() => {
    const d = entero(f.dispositivos); const m = entero(f.minutos);
    if (!f.automatico || !d || m === undefined) { setSimulado(null); return; }
    const t = setTimeout(() => {
      planesAdminApi.precioSimulado(d, m).then((r) => setSimulado(r.data.precio_cents)).catch(() => setSimulado(null));
    }, 400);
    return () => clearTimeout(t);
  }, [f.automatico, f.dispositivos, f.minutos]);
  const [guardando, setGuardando] = useState(false);
  const set = (k: string) => (v: any) => setF((x) => ({ ...x, [k]: v }));

  const guardar = async () => {
    const datos: any = {
      nombre: f.nombre.trim(), descripcion: f.descripcion.trim() || null, dispositivos: entero(f.dispositivos),
      precio_cents: centavos(f.precio), duracion_dias: entero(f.duracion), minutos_voz_mes: entero(f.minutos),
      cuenta_culqi_id: f.cuenta, activo: f.activo, destacado: f.destacado, orden: entero(f.orden) ?? 0,
      precio_automatico: f.automatico,
    };
    if (f.automatico) datos.precio_cents = simulado ?? plan.precio_cents ?? 100;  // la base de datos lo recalcula
    setGuardando(true);
    try {
      if (nuevo) await planesAdminApi.crearPlan({ ...datos, codigo: f.codigo.trim().toLowerCase() });
      else await planesAdminApi.editarPlan(plan.id, datos);
      Toast.show({ type: 'success', text1: 'Plan guardado' });
      onGuardado();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: 'No se pudo guardar', text2: mensajeErrorApi(e, '') });
    } finally {
      setGuardando(false);
    }
  };

  const elegirCuenta = () => Alert.alert('Cuenta Culqi del plan', 'Aquí entra el dinero de este plan.',
    [...cuentas.map((c: any) => ({ text: `${c.nombre} (${c.modo})`, onPress: () => set('cuenta')(c.id) })),
     { text: 'Cancelar', style: 'cancel' as const }]);

  return (
    <Hoja titulo={nuevo ? 'Nuevo plan' : 'Editar plan'} onCerrar={onCerrar} onGuardar={guardar} guardando={guardando}>
      {nuevo && <Campo label="Código (sin espacios, ej. bodega-anual)" value={f.codigo} onChangeText={set('codigo')} autoCapitalize="none" />}
      <Campo label="Nombre" value={f.nombre} onChangeText={set('nombre')} />
      <Campo label="Descripción" value={f.descripcion} onChangeText={set('descripcion')} />
      <Interruptor label="Precio automático (según la fórmula)" valor={f.automatico} onChange={set('automatico')} />
      {f.automatico
        ? <Text style={s.sub}>Precio calculado: {simulado != null ? soles(simulado) : '…'} (IGV incluido). Cambia al mover dispositivos o minutos.</Text>
        : <Campo label="Precio (S/, IGV incluido)" value={f.precio} onChangeText={(v: string) => set('precio')(soloDecimal(v))} keyboardType="decimal-pad" />}
      <Campo label="Dispositivos" value={f.dispositivos} onChangeText={(v: string) => set('dispositivos')(soloEntero(v))} keyboardType="number-pad" />
      <Campo label="Minutos de voz al mes" value={f.minutos} onChangeText={(v: string) => set('minutos')(soloEntero(v))} keyboardType="number-pad" />
      <Campo label="Días que dura" value={f.duracion} onChangeText={(v: string) => set('duracion')(soloEntero(v))} keyboardType="number-pad" />
      <Campo label="Orden en la lista" value={f.orden} onChangeText={(v: string) => set('orden')(soloEntero(v))} keyboardType="number-pad" />
      <Text style={s.label}>Cuenta Culqi</Text>
      <TouchableOpacity style={s.input} onPress={elegirCuenta}>
        <Text style={{ color: Colors.textPrimary }}>{cuentas.find((c: any) => c.id === f.cuenta)?.nombre ?? 'Elegir…'}</Text>
      </TouchableOpacity>
      <Interruptor label="A la venta" valor={f.activo} onChange={set('activo')} />
      <Interruptor label="Destacado (recomendado)" valor={f.destacado} onChange={set('destacado')} />
    </Hoja>
  );
}

function EditorCuenta({ cuenta, onCerrar, onGuardado }: any) {
  const nueva = !cuenta.id;
  const [f, setF] = useState({ nombre: cuenta.nombre ?? '', modo: cuenta.modo ?? 'test', public_key: cuenta.public_key ?? '',
                               secret_key: '', activa: cuenta.activa ?? true });
  const [guardando, setGuardando] = useState(false);
  const set = (k: string) => (v: any) => setF((x) => ({ ...x, [k]: v }));

  const guardar = async () => {
    const datos: any = { nombre: f.nombre.trim(), modo: f.modo, public_key: f.public_key.trim(), activa: f.activa };
    if (f.secret_key.trim()) datos.secret_key = f.secret_key.trim();   // vacío = no cambiar
    setGuardando(true);
    try {
      if (nueva) await planesAdminApi.crearCuenta(datos);
      else await planesAdminApi.editarCuenta(cuenta.id, datos);
      Toast.show({ type: 'success', text1: 'Cuenta guardada' });
      onGuardado();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: 'No se pudo guardar', text2: mensajeErrorApi(e, 'Revisa las llaves: pk_test_/pk_live_ y sk_test_/sk_live_') });
    } finally {
      setGuardando(false);
    }
  };

  return (
    <Hoja titulo={nueva ? 'Nueva cuenta Culqi' : 'Editar cuenta Culqi'} onCerrar={onCerrar} onGuardar={guardar} guardando={guardando}>
      <Campo label="Nombre" value={f.nombre} onChangeText={set('nombre')} />
      <Interruptor label={f.modo === 'live' ? 'Producción (cobros reales)' : 'Pruebas (sin cobro real)'} valor={f.modo === 'live'}
                   onChange={(v: boolean) => set('modo')(v ? 'live' : 'test')} />
      <Campo label="Llave pública (pk_…)" value={f.public_key} onChangeText={set('public_key')} autoCapitalize="none" />
      <Campo label={nueva ? 'Llave secreta (sk_…)' : `Llave secreta: ${cuenta.secret_configurada ? cuenta.secret_key_mask ?? 'configurada' : 'FALTA'} — escribe una nueva solo para cambiarla`}
             value={f.secret_key} onChangeText={set('secret_key')} autoCapitalize="none" secureTextEntry />
    </Hoja>
  );
}

const CAMPOS_PRECIO: [string, string, 'pct' | 'soles' | 'num'][] = [
  ['margen_objetivo', 'Margen objetivo (ganancia neta sobre el precio)', 'pct'],
  ['uso_minutos', 'Uso de los minutos con que se calcula el precio', 'pct'],
  ['cargo_por_dispositivo_cents', 'Cargo por dispositivo (S/)', 'soles'],
  ['costo_fijo_mensual_cents', 'Costo fijo del mes: servidores + contador (S/)', 'soles'],
  ['clientes_estimados', 'Clientes estimados (reparten el costo fijo)', 'num'],
  ['tipo_cambio', 'Tipo de cambio (S/ por US$)', 'num'],
  ['retencion_no_domiciliados', 'Retención de renta a no domiciliados', 'pct'],
  ['igv', 'IGV', 'pct'],
  ['renta', 'Impuesto a la renta', 'pct'],
  ['culqi_pct', 'Comisión Culqi', 'pct'],
  ['culqi_fijo_cents', 'Comisión fija Culqi (S/)', 'soles'],
  ['segundos_por_comando', 'Segundos de audio por comando', 'num'],
  ['tokens_entrada', 'Tokens de entrada por comando', 'num'],
  ['tokens_salida', 'Tokens de salida por comando', 'num'],
];

function EditorParametros({ onCerrar, onGuardado }: any) {
  const [f, setF] = useState<Record<string, string> | null>(null);
  const [guardando, setGuardando] = useState(false);
  useEffect(() => {
    planesAdminApi.parametrosPrecio().then((r) => {
      const v: Record<string, string> = {};
      for (const [k, , t] of CAMPOS_PRECIO) {
        const x = r.data[k];
        v[k] = t === 'pct' ? String(+(x * 100).toFixed(3)) : t === 'soles' ? (x / 100).toFixed(2) : String(x);
      }
      setF(v);
    }).catch((e: any) => { Toast.show({ type: 'error', text1: 'No se pudo cargar', text2: mensajeErrorApi(e, '') }); onCerrar(); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const guardar = async () => {
    if (!f) return;
    const datos: any = {};
    for (const [k, , t] of CAMPOS_PRECIO) {
      const n = decimal(f[k]);
      if (n === undefined) continue;
      datos[k] = t === 'pct' ? n / 100 : t === 'soles' ? Math.round(n * 100) : (k.startsWith('tokens') || k === 'clientes_estimados' ? Math.round(n) : n);
    }
    setGuardando(true);
    try {
      await planesAdminApi.editarParametrosPrecio(datos);
      Toast.show({ type: 'success', text1: 'Fórmula guardada', text2: 'Los planes automáticos se recalcularon' });
      onGuardado();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: 'No se pudo guardar', text2: mensajeErrorApi(e, '') });
    } finally {
      setGuardando(false);
    }
  };

  return (
    <Hoja titulo="Fórmula de precio automático" onCerrar={onCerrar} onGuardar={guardar} guardando={guardando}>
      {!f ? <ActivityIndicator color={Colors.primary} /> : CAMPOS_PRECIO.map(([k, label, t]) => (
        <Campo key={k} label={`${label}${t === 'pct' ? ' (%)' : ''}`} value={f[k]}
               onChangeText={(v: string) => setF((x) => ({ ...(x as any), [k]: soloDecimal(v) }))} keyboardType="decimal-pad" />
      ))}
    </Hoja>
  );
}

function EditorModelo({ modelo, onCerrar, onGuardado }: any) {
  const audio = modelo.tipo === 'transcripcion';
  const [f, setF] = useState({
    minuto: String(modelo.usd_por_minuto ?? ''), entrada: String(modelo.usd_entrada_millon ?? ''),
    salida: String(modelo.usd_salida_millon ?? ''),
  });
  const [guardando, setGuardando] = useState(false);
  const set = (k: string) => (v: any) => setF((x) => ({ ...x, [k]: v }));
  const guardar = async () => {
    setGuardando(true);
    try {
      await planesAdminApi.editarModelo(modelo.modelo, audio
        ? { usd_por_minuto: decimal(f.minuto) }
        : { usd_entrada_millon: decimal(f.entrada), usd_salida_millon: decimal(f.salida) });
      Toast.show({ type: 'success', text1: 'Precio guardado' });
      onGuardado();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: 'No se pudo guardar', text2: mensajeErrorApi(e, '') });
    } finally {
      setGuardando(false);
    }
  };
  return (
    <Hoja titulo={modelo.modelo} onCerrar={onCerrar} onGuardar={guardar} guardando={guardando}>
      {audio
        ? <Campo label="USD por minuto de audio" value={f.minuto} onChangeText={(v: string) => set('minuto')(soloDecimal(v))} keyboardType="decimal-pad" />
        : <>
            <Campo label="USD por 1 millón de tokens de entrada" value={f.entrada} onChangeText={(v: string) => set('entrada')(soloDecimal(v))} keyboardType="decimal-pad" />
            <Campo label="USD por 1 millón de tokens de salida" value={f.salida} onChangeText={(v: string) => set('salida')(soloDecimal(v))} keyboardType="decimal-pad" />
          </>}
    </Hoja>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  centro: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: Spacing.md },
  title: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary, marginBottom: Spacing.sm },
  tabs: { flexDirection: 'row', marginHorizontal: Spacing.md, backgroundColor: Colors.gray100, borderRadius: Radius.md, padding: 3 },
  tab: { flex: 1, paddingVertical: Spacing.sm, alignItems: 'center', borderRadius: Radius.sm },
  tabActiva: { backgroundColor: Colors.white },
  tabTexto: { fontSize: Typography.sm, color: Colors.textSecondary },
  tabTextoActivo: { color: Colors.textPrimary, fontWeight: '700' },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl * 2 },
  seccion: { fontSize: Typography.md, fontWeight: '700', color: Colors.textPrimary, marginTop: Spacing.lg, marginBottom: Spacing.sm },
  ayuda: { fontSize: Typography.xs, color: Colors.textSecondary, marginBottom: Spacing.sm, lineHeight: 18 },
  card: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.md, marginBottom: Spacing.sm,
          borderWidth: 1, borderColor: Colors.gray200 },
  fila: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  cardTitulo: { fontSize: Typography.md, fontWeight: '700', color: Colors.textPrimary, flexShrink: 1 },
  cardPrecio: { fontSize: Typography.md, fontWeight: '700', color: Colors.primary },
  etiqueta: { fontSize: Typography.xs, fontWeight: '700' },
  sub: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: 2 },
  label: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: Spacing.sm, marginBottom: 4 },
  input: { backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md,
           paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm, color: Colors.textPrimary, fontSize: Typography.md },
  btn: { backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.md, alignItems: 'center', marginTop: Spacing.md },
  btnTexto: { color: Colors.white, fontWeight: '700', fontSize: Typography.md },
  enlace: { color: Colors.primary, fontWeight: '600', fontSize: Typography.md },
  modalFondo: { flex: 1, backgroundColor: 'rgba(0,0,0,0.35)', justifyContent: 'flex-end' },
  modal: { backgroundColor: Colors.background, borderTopLeftRadius: Radius.lg, borderTopRightRadius: Radius.lg,
           padding: Spacing.md, maxHeight: '88%' },
});
