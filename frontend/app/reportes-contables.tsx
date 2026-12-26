/**
 * [v2.1] Reportes para el contador — 5 reportes mensuales en PDF y Excel.
 *
 * [APRENDE] Diseño aprobado en el lienzo "CaseritoAI — Reportes contables".
 * El backend (app/services/reportes_contables*.py) calcula y da formato; esta
 * pantalla solo elige el mes, descarga el archivo y abre el menú de compartir
 * de Android (WhatsApp, correo, Drive...) para mandárselo al contador.
 * Los datos fiscales (RUC, dirección, régimen) se editan aquí mismo porque
 * van en la cabecera de cada reporte.
 */
import React, { useCallback, useEffect, useState } from 'react';
import {
  View, Text, StyleSheet, TouchableOpacity, ActivityIndicator, ScrollView, TextInput,
  KeyboardAvoidingView, Platform,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import Toast from 'react-native-toast-message';

import { negocioApi, reportesApi, TipoContable } from '../src/services/api';
import { useAuthStore } from '../src/store/authStore';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../src/theme';
import { Ayuda } from '../src/components/common/Ayuda';

const MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto',
  'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];

const REPORTES: { tipo: TipoContable; titulo: string; detalle: string; icono: keyof typeof Ionicons.glyphMap }[] = [
  { tipo: 'resultados', titulo: 'Estado de resultados', icono: 'stats-chart-outline',
    detalle: 'Ventas, costo de ventas y utilidad bruta, comparado con el mes anterior' },
  { tipo: 'ventas', titulo: 'Registro de ventas', icono: 'receipt-outline',
    detalle: 'Cada operación con base imponible, IGV y total' },
  { tipo: 'cobrar', titulo: 'Cuentas por cobrar', icono: 'people-outline',
    detalle: 'Fiados pendientes por antigüedad: 0–30, 31–60, 61–90 y +90 días' },
  { tipo: 'inventario', titulo: 'Inventario valorizado', icono: 'cube-outline',
    detalle: 'Existencias al costo promedio y conciliación del mes' },
  { tipo: 'compras', titulo: 'Registro de compras', icono: 'cart-outline',
    detalle: 'Compras a proveedores con IGV (crédito fiscal)' },
];

const REGIMENES: { clave: string; nombre: string }[] = [
  { clave: 'NRUS', nombre: 'Nuevo RUS' },
  { clave: 'RER', nombre: 'Especial (RER)' },
  { clave: 'MYPE', nombre: 'MYPE Tributario' },
  { clave: 'GENERAL', nombre: 'General' },
];

type Datos = { ruc: string; direccion: string; regimen_tributario: string };

/** Con responseType 'blob', el error del backend también llega como Blob: hay que leerlo. */
async function mensajeDeError(e: any): Promise<string> {
  const data = e?.response?.data;
  if (data instanceof Blob) {
    try {
      // Blob.text() no existe en React Native: se lee con FileReader.
      const texto = await new Promise<string>((resolve, reject) => {
        const r = new FileReader();
        r.onloadend = () => resolve(String(r.result || ''));
        r.onerror = reject;
        r.readAsText(data);
      });
      return JSON.parse(texto)?.detail || 'No se pudo generar el reporte';
    } catch {
      return 'No se pudo generar el reporte';
    }
  }
  if (!e?.response) return 'Sin conexión. Revisa tu internet e intenta de nuevo.';
  return e?.response?.data?.detail || 'No se pudo generar el reporte';
}

function blobABase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => resolve(String(reader.result).split(',')[1] || '');
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

export default function ReportesContablesScreen() {
  const usuario = useAuthStore((s) => s.usuario);
  const hoy = new Date();
  const [anio, setAnio] = useState(hoy.getFullYear());
  const [mes, setMes] = useState(hoy.getMonth() + 1);
  const [descargando, setDescargando] = useState<string | null>(null);
  const [datos, setDatos] = useState<Datos>({ ruc: '', direccion: '', regimen_tributario: '' });
  const [editando, setEditando] = useState(false);
  const [guardando, setGuardando] = useState(false);

  const esMesActual = anio === hoy.getFullYear() && mes === hoy.getMonth() + 1;

  useEffect(() => {
    negocioApi.datosFiscales()
      .then((r) => {
        const d = { ruc: r.data.ruc || '', direccion: r.data.direccion || '', regimen_tributario: r.data.regimen_tributario || '' };
        setDatos(d);
        if (!d.ruc) setEditando(true);
      })
      .catch(() => setEditando(true));
  }, []);

  const cambiarMes = (delta: number) => {
    let m = mes + delta;
    let a = anio;
    if (m < 1) { m = 12; a -= 1; }
    if (m > 12) { m = 1; a += 1; }
    if (a > hoy.getFullYear() || (a === hoy.getFullYear() && m > hoy.getMonth() + 1)) return;
    setMes(m);
    setAnio(a);
  };

  const descargar = useCallback(async (tipo: TipoContable, formato: 'pdf' | 'excel') => {
    const clave = `${tipo}-${formato}`;
    setDescargando(clave);
    try {
      const res = await reportesApi.contable(tipo, anio, mes, formato);
      const ext = formato === 'pdf' ? 'pdf' : 'xlsx';
      const nombre = `${tipo}-${anio}-${String(mes).padStart(2, '0')}.${ext}`;
      const ruta = `${FileSystem.cacheDirectory}${nombre}`;
      await FileSystem.writeAsStringAsync(ruta, await blobABase64(res.data), { encoding: FileSystem.EncodingType.Base64 });
      await Sharing.shareAsync(ruta, {
        mimeType: formato === 'pdf' ? 'application/pdf'
          : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        dialogTitle: 'Enviar al contador',
      });
    } catch (e) {
      Toast.show({ type: 'error', text1: 'No se pudo generar el reporte', text2: await mensajeDeError(e) });
    } finally {
      setDescargando(null);
    }
  }, [anio, mes]);

  const guardarDatos = async () => {
    setGuardando(true);
    try {
      const r = await negocioApi.actualizarDatosFiscales({
        ruc: datos.ruc.trim() || null,
        direccion: datos.direccion.trim() || null,
        regimen_tributario: datos.regimen_tributario || null,
      });
      setDatos({ ruc: r.data.ruc || '', direccion: r.data.direccion || '', regimen_tributario: r.data.regimen_tributario || '' });
      setEditando(false);
      Toast.show({ type: 'success', text1: 'Datos fiscales guardados' });
    } catch (e: any) {
      const det = e?.response?.data?.detail;
      const msg = Array.isArray(det) ? (det[0]?.msg || '').replace('Value error, ', '') : det;
      Toast.show({ type: 'error', text1: 'No se pudo guardar', text2: msg || 'Revisa los datos e intenta de nuevo' });
    } finally {
      setGuardando(false);
    }
  };

  if (!usuario?.es_admin) {
    return (
      <SafeAreaView style={s.safe} edges={['top']}>
        <Encabezado />
        <Text style={[s.ayuda, { padding: Spacing.xl, textAlign: 'center' }]}>
          Solo el administrador del negocio puede generar los reportes para el contador.
        </Text>
      </SafeAreaView>
    );
  }

  const regimenNombre = REGIMENES.find((r) => r.clave === datos.regimen_tributario)?.nombre || 'No indicado';

  return (
    <SafeAreaView style={s.safe} edges={['top']}>
      <Encabezado />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">

          {/* Selector de mes */}
          <View style={s.mesFila}>
            <TouchableOpacity style={s.mesBtn} onPress={() => cambiarMes(-1)} accessibilityLabel="Mes anterior">
              <Ionicons name="chevron-back" size={moderateScale(22)} color={Colors.primary} />
            </TouchableOpacity>
            <View style={{ alignItems: 'center' }}>
              <Text style={s.mesTexto}>{MESES[mes - 1]} {anio}</Text>
              <Text style={s.ayuda}>{esMesActual ? 'Mes en curso: hasta hoy' : 'Mes completo'}</Text>
            </View>
            <TouchableOpacity style={[s.mesBtn, esMesActual && { opacity: 0.3 }]} onPress={() => cambiarMes(1)}
              disabled={esMesActual} accessibilityLabel="Mes siguiente">
              <Ionicons name="chevron-forward" size={moderateScale(22)} color={Colors.primary} />
            </TouchableOpacity>
          </View>

          {/* Datos fiscales */}
          <View style={s.tarjeta}>
            <View style={s.filaTitulo}>
              <Text style={s.seccion}>Datos del negocio</Text>
              {!editando && (
                <TouchableOpacity onPress={() => setEditando(true)}>
                  <Text style={s.enlace}>Editar</Text>
                </TouchableOpacity>
              )}
            </View>
            {editando ? (
              <View style={{ gap: Spacing.sm }}>
                {!datos.ruc && (
                  <Text style={s.aviso}>Agrega tu RUC: el contador lo necesita en cada reporte.</Text>
                )}
                <Text style={s.label}>RUC</Text>
                <TextInput style={s.input} value={datos.ruc} onChangeText={(v) => setDatos({ ...datos, ruc: v.replace(/\D/g, '') })}
                  keyboardType="number-pad" maxLength={11} placeholder="20XXXXXXXXX" placeholderTextColor={Colors.textDisabled} />
                <Text style={s.label}>Dirección fiscal</Text>
                <TextInput style={s.input} value={datos.direccion} onChangeText={(v) => setDatos({ ...datos, direccion: v })}
                  maxLength={200} placeholder="Av. ..., distrito" placeholderTextColor={Colors.textDisabled} />
                <Text style={s.label}>Régimen tributario</Text>
                <View style={s.chips}>
                  {REGIMENES.map((r) => (
                    <TouchableOpacity key={r.clave} onPress={() => setDatos({ ...datos, regimen_tributario: r.clave })}
                      style={[s.chip, datos.regimen_tributario === r.clave && s.chipActivo]}>
                      <Text style={[s.chipTexto, datos.regimen_tributario === r.clave && { color: Colors.white }]}>{r.nombre}</Text>
                    </TouchableOpacity>
                  ))}
                </View>
                <Text style={s.ayuda}>En Nuevo RUS el registro de ventas no desagrega IGV.</Text>
                <TouchableOpacity style={s.botonPrimario} onPress={guardarDatos} disabled={guardando}>
                  {guardando ? <ActivityIndicator color={Colors.white} /> : <Text style={s.botonPrimarioTexto}>Guardar</Text>}
                </TouchableOpacity>
              </View>
            ) : (
              <View style={{ gap: 2 }}>
                <Text style={s.dato}>RUC {datos.ruc || '—'}</Text>
                {!!datos.direccion && <Text style={s.ayuda}>{datos.direccion}</Text>}
                <Text style={s.ayuda}>Régimen: {regimenNombre}</Text>
              </View>
            )}
          </View>

          {/* Los 5 reportes */}
          {REPORTES.map((r) => (
            <View key={r.tipo} style={s.tarjeta}>
              <View style={{ flexDirection: 'row', gap: Spacing.md, alignItems: 'flex-start' }}>
                <Ionicons name={r.icono} size={moderateScale(22)} color={Colors.primary} />
                <View style={{ flex: 1 }}>
                  <Text style={s.reporteTitulo}>{r.titulo}</Text>
                  <Text style={s.ayuda}>{r.detalle}</Text>
                </View>
              </View>
              <View style={s.botones}>
                {(['pdf', 'excel'] as const).map((f) => {
                  const clave = `${r.tipo}-${f}`;
                  return (
                    <TouchableOpacity key={f} style={s.botonFormato} onPress={() => descargar(r.tipo, f)}
                      disabled={descargando !== null} accessibilityLabel={`${r.titulo} en ${f === 'pdf' ? 'PDF' : 'Excel'}`}>
                      {descargando === clave ? <ActivityIndicator color={Colors.primary} /> : (
                        <>
                          <Ionicons name={f === 'pdf' ? 'document-text-outline' : 'grid-outline'} size={moderateScale(18)} color={Colors.primary} />
                          <Text style={s.botonFormatoTexto}>{f === 'pdf' ? 'PDF' : 'Excel'}</Text>
                        </>
                      )}
                    </TouchableOpacity>
                  );
                })}
              </View>
            </View>
          ))}

          <Text style={[s.ayuda, { textAlign: 'center', marginTop: Spacing.sm }]}>
            Documentos de gestión interna. No reemplazan los libros electrónicos de SUNAT.
          </Text>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

function Encabezado() {
  return (
    <View style={s.header}>
      <TouchableOpacity onPress={() => router.back()} accessibilityLabel="Volver" style={{ padding: Spacing.xs }}>
        <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
      </TouchableOpacity>
      <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[s.titulo, { flexShrink: 1 }]} numberOfLines={2}>Reportes para el contador</Text><Ayuda id="reportesContables" /></View>
    </View>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  titulo: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  scroll: { padding: Spacing.base, gap: Spacing.md, paddingBottom: Spacing['3xl'] },
  mesFila: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', backgroundColor: Colors.surface,
    borderRadius: Radius.lg, borderWidth: 1, borderColor: Colors.border, padding: Spacing.sm },
  mesBtn: { padding: Spacing.sm, minWidth: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  mesTexto: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  tarjeta: { backgroundColor: Colors.surface, borderRadius: Radius.lg, borderWidth: 1, borderColor: Colors.border,
    padding: Spacing.base, gap: Spacing.md },
  filaTitulo: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  seccion: { fontSize: Typography.sm, fontWeight: Typography.bold, color: Colors.primary, textTransform: 'uppercase', letterSpacing: 0.6 },
  enlace: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.primary },
  dato: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.textPrimary },
  label: { fontSize: Typography.sm, color: Colors.textSecondary },
  input: { borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.md, paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm, fontSize: Typography.base, color: Colors.textPrimary, minHeight: 44 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm },
  chip: { borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.full, paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm, minHeight: 40, justifyContent: 'center' },
  chipActivo: { backgroundColor: Colors.primary, borderColor: Colors.primary },
  chipTexto: { fontSize: Typography.sm, color: Colors.textPrimary },
  aviso: { fontSize: Typography.sm, color: Colors.warning, backgroundColor: Colors.warningLight, padding: Spacing.sm, borderRadius: Radius.md },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary, lineHeight: Typography.sm * 1.4 },
  botonPrimario: { backgroundColor: Colors.primary, borderRadius: Radius.md, minHeight: 44, alignItems: 'center',
    justifyContent: 'center', marginTop: Spacing.xs },
  botonPrimarioTexto: { color: Colors.white, fontWeight: Typography.semibold, fontSize: Typography.base },
  reporteTitulo: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.textPrimary, marginBottom: 2 },
  botones: { flexDirection: 'row', gap: Spacing.sm },
  botonFormato: { flex: 1, flexDirection: 'row', gap: Spacing.xs, alignItems: 'center', justifyContent: 'center',
    borderWidth: 1, borderColor: Colors.primary, borderRadius: Radius.md, minHeight: 44 },
  botonFormatoTexto: { color: Colors.primary, fontWeight: Typography.semibold, fontSize: Typography.sm },
});
