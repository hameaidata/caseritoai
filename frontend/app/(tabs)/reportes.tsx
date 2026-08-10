import React, { useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, TouchableOpacity, ActivityIndicator, ScrollView,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import * as FileSystem from 'expo-file-system';
import * as Sharing from 'expo-sharing';
import Toast from 'react-native-toast-message';

import { reportesApi, TipoDashboard } from '../../src/services/api';
import { Card } from '../../src/components/common/Card';
<<<<<<< HEAD
import { ErrorBoundary } from '../../src/components/common/ErrorBoundary';
=======
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../src/theme';

type Periodo = 'hoy' | 'semana' | 'mes';
type Formato = 'pdf' | 'excel';

// Acentos propios de esta pantalla (no tocan el theme global): morado para
// medios de pago digitales (Yape/Plin), consistente con el resto de la app
// donde Colors.secondary ya es el verde de "positivo/pagos" y Colors.danger
// el rojo de "deuda/alerta".
const PURPURA = '#6366F1';
const PURPURA_LIGHT = '#EEF0FD';
const AMBAR = '#B45309';
const AMBAR_LIGHT = '#FBF0DE';

<<<<<<< HEAD
// Helpers defensivos: `data` llega tipado `any` desde el backend (JSON),
// así que TypeScript no puede garantizar en tiempo de compilación que la
// forma real coincida con las interfaces de abajo. Sin un Error Boundary
// esto sería fatal: un .map() sobre undefined o un .toFixed() sobre null
// revienta el render y, en un build de producción (sin pantalla roja de
// desarrollo), cierra la app entera. arr()/num() evitan el crash aunque
// llegue un campo faltante o nulo; el ErrorBoundary de más abajo es la
// segunda red de seguridad para cualquier caso no cubierto por estos.
const arr = <T,>(x: T[] | undefined | null): T[] => (Array.isArray(x) ? x : []);
const num = (x: any): number => (typeof x === 'number' && !isNaN(x) ? x : 0);
const money = (n: any) => `S/ ${num(n).toFixed(2)}`;
=======
const money = (n: number) => `S/ ${n.toFixed(2)}`;
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4

// ── Tipos de las respuestas JSON del backend (ver reporte_service.py) ──────
interface ResumenData {
  periodo_label: string;
  venta_total: number;
  cantidad_transacciones: number;
  variacion_pct: number | null;
  ticket_promedio: number;
  clientes_atendidos: number;
  metodos_pago: { metodo: string; monto: number; pct: number }[];
  serie_7dias: { fecha: string; venta: number }[];
  producto_estrella: { nombre: string; unidades: number; ingresos: number } | null;
}
interface FiadosData {
  periodo_label: string;
  total_por_cobrar: number;
  num_deudores: number;
  en_riesgo: number;
  cobrado_periodo: number;
  clientes: { id: string; nombre: string; celular: string | null; monto: number; dias_antiguedad: number; semaforo: 'VERDE' | 'AMARILLO' | 'ROJO' }[];
}
interface InventarioData {
  periodo_label: string;
  valor_total_stock: number;
  total_productos: number;
  productos_criticos: number;
  alertas: { nombre: string; stock: number; minimo: number; estado: 'CRITICO' | 'BAJO' }[];
  abc: { clase: 'A' | 'B' | 'C'; pct_productos: number; pct_venta: number }[];
}
interface ResultadosData {
  periodo_label: string;
  ingresos: number;
  costo_ventas: number;
  utilidad_bruta: number;
  margen_pct: number | null;
  variacion_pct: number | null;
  cobros_fiado: number;
  tendencia_6meses: { mes: string; utilidad: number }[];
}

const TABS: { key: TipoDashboard; label: string; icon: keyof typeof Ionicons.glyphMap }[] = [
  { key: 'resumen', label: 'Resumen', icon: 'today-outline' },
  { key: 'fiados', label: 'Fiados', icon: 'people-outline' },
  { key: 'inventario', label: 'Inventario', icon: 'cube-outline' },
  { key: 'resultados', label: 'Resultados', icon: 'trending-up-outline' },
];

const PERIODOS: { key: Periodo; label: string }[] = [
  { key: 'hoy', label: 'Hoy' },
  { key: 'semana', label: 'Semana' },
  { key: 'mes', label: 'Mes' },
];

export default function ReportesScreen() {
  const [tab, setTab] = useState<TipoDashboard>('resumen');
  const [periodo, setPeriodo] = useState<Periodo>('hoy');
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [descargando, setDescargando] = useState<Formato | null>(null);
  const [loadingGeneral, setLoadingGeneral] = useState(false);

  const cargar = useCallback(async (t: TipoDashboard, p: Periodo) => {
    setLoading(true);
    try {
      const res = await reportesApi.dashboard(t, p);
      setData(res.data);
    } catch {
      Toast.show({ type: 'error', text1: 'No se pudo cargar el reporte' });
      setData(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      cargar(tab, periodo);
    }, [tab, periodo, cargar])
  );

  const compartirArchivo = async (blob: Blob, fileName: string) => {
    const path = `${FileSystem.documentDirectory}${fileName}`;
    const reader = new FileReader();
    reader.readAsDataURL(blob);
    reader.onloadend = async () => {
      const base64 = (reader.result as string).split(',')[1];
      await FileSystem.writeAsStringAsync(path, base64, { encoding: FileSystem.EncodingType.Base64 });
      await Sharing.shareAsync(path);
    };
  };

  const descargarDashboard = async (formato: Formato) => {
    setDescargando(formato);
    try {
      const res = await reportesApi.dashboardArchivo(tab, periodo, formato);
      const ext = formato === 'pdf' ? 'pdf' : 'xlsx';
      await compartirArchivo(res.data, `reporte_${tab}_${periodo}_${Date.now()}.${ext}`);
    } catch {
      Toast.show({ type: 'error', text1: 'Error al generar el archivo' });
    } finally {
      setDescargando(null);
    }
  };

  const descargarGeneral = async (formato: Formato) => {
    setLoadingGeneral(true);
    try {
      const res = await reportesApi.general(periodo, formato);
      const ext = formato === 'pdf' ? 'pdf' : 'xlsx';
      await compartirArchivo(res.data, `reporte_general_${periodo}_${Date.now()}.${ext}`);
    } catch {
      Toast.show({ type: 'error', text1: 'Error al generar reporte' });
    } finally {
      setLoadingGeneral(false);
    }
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <Text style={styles.title}>Reportes</Text>
      </View>

      {/* Sub-pestañas de dashboard */}
      <View style={styles.tabsRow}>
        {TABS.map((t) => (
          <TouchableOpacity
            key={t.key}
            style={[styles.tabBtn, tab === t.key && styles.tabBtnActive]}
            onPress={() => setTab(t.key)}
          >
            <Ionicons name={t.icon} size={moderateScale(16)} color={tab === t.key ? Colors.white : Colors.textSecondary} />
            <Text style={[styles.tabLabel, tab === t.key && styles.tabLabelActive]}>{t.label}</Text>
          </TouchableOpacity>
        ))}
      </View>

      <ScrollView contentContainerStyle={styles.scroll}>
        {/* Selector de período */}
        <View style={styles.periodoRow}>
          {PERIODOS.map((p) => (
            <TouchableOpacity
              key={p.key}
              style={[styles.periodoBtn, periodo === p.key && styles.periodoBtnActive]}
              onPress={() => setPeriodo(p.key)}
            >
              <Text style={[styles.periodoLabel, periodo === p.key && styles.periodoLabelActive]}>{p.label}</Text>
            </TouchableOpacity>
          ))}
        </View>

        {loading ? (
          <ActivityIndicator color={Colors.primary} style={{ marginTop: Spacing['2xl'] }} />
        ) : !data ? (
          <Card style={{ alignItems: 'center', paddingVertical: Spacing.xl }}>
            <Text style={{ color: Colors.textSecondary }}>No se pudo cargar este reporte.</Text>
          </Card>
        ) : (
          <>
<<<<<<< HEAD
            {/* key={tab}: si el error boundary atrapa algo, cambiar de
                pestaña vuelve a montar un boundary limpio en vez de quedar
                pegado en el estado de error de la pestaña anterior. */}
            <ErrorBoundary contexto={`reportes:${tab}`} key={tab}>
              {tab === 'resumen' && <VistaResumen data={data as ResumenData} />}
              {tab === 'fiados' && <VistaFiados data={data as FiadosData} />}
              {tab === 'inventario' && <VistaInventario data={data as InventarioData} />}
              {tab === 'resultados' && <VistaResultados data={data as ResultadosData} />}
            </ErrorBoundary>
=======
            {tab === 'resumen' && <VistaResumen data={data as ResumenData} />}
            {tab === 'fiados' && <VistaFiados data={data as FiadosData} />}
            {tab === 'inventario' && <VistaInventario data={data as InventarioData} />}
            {tab === 'resultados' && <VistaResultados data={data as ResultadosData} />}
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4

            {/* Descargar este dashboard */}
            <Card style={styles.descargaCard}>
              <Text style={styles.descargaTitle}>Descargar este reporte</Text>
              <Text style={styles.descargaSub}>{data.periodo_label}</Text>
              <View style={styles.btnsRow}>
                <TouchableOpacity
                  style={[styles.formatBtn, { backgroundColor: Colors.dangerLight }]}
                  onPress={() => descargarDashboard('pdf')}
                  disabled={descargando !== null}
                >
                  {descargando === 'pdf' ? (
                    <ActivityIndicator color={Colors.danger} />
                  ) : (
                    <>
                      <Ionicons name="document-text" size={moderateScale(22)} color={Colors.danger} />
                      <Text style={[styles.formatLabel, { color: Colors.danger }]}>PDF</Text>
                    </>
                  )}
                </TouchableOpacity>
                <TouchableOpacity
                  style={[styles.formatBtn, { backgroundColor: Colors.secondaryLight }]}
                  onPress={() => descargarDashboard('excel')}
                  disabled={descargando !== null}
                >
                  {descargando === 'excel' ? (
                    <ActivityIndicator color={Colors.secondary} />
                  ) : (
                    <>
                      <Ionicons name="grid" size={moderateScale(22)} color={Colors.secondary} />
                      <Text style={[styles.formatLabel, { color: Colors.secondary }]}>Excel</Text>
                    </>
                  )}
                </TouchableOpacity>
              </View>
            </Card>
          </>
        )}

        {/* Reporte general — funcionalidad existente, sin cambios */}
        <Card style={styles.descargaCard}>
          <Text style={styles.descargaTitle}>Reporte General</Text>
          <Text style={styles.descargaSub}>
            Resumen de clientes, deudas y proveedores del período seleccionado
          </Text>
          {loadingGeneral ? (
            <ActivityIndicator color={Colors.primary} style={{ marginTop: Spacing.base }} />
          ) : (
            <View style={styles.btnsRow}>
              <TouchableOpacity style={[styles.formatBtn, { backgroundColor: Colors.dangerLight }]} onPress={() => descargarGeneral('pdf')}>
                <Ionicons name="document-text" size={moderateScale(24)} color={Colors.danger} />
                <Text style={[styles.formatLabel, { color: Colors.danger }]}>PDF</Text>
              </TouchableOpacity>
              <TouchableOpacity style={[styles.formatBtn, { backgroundColor: Colors.secondaryLight }]} onPress={() => descargarGeneral('excel')}>
                <Ionicons name="grid" size={moderateScale(24)} color={Colors.secondary} />
                <Text style={[styles.formatLabel, { color: Colors.secondary }]}>Excel</Text>
              </TouchableOpacity>
            </View>
          )}
        </Card>
      </ScrollView>
    </SafeAreaView>
  );
}

// ══════════════════════════════════════════════════════════════════════════
// Sub-componentes de cada dashboard
// ══════════════════════════════════════════════════════════════════════════

function Kpi({ valor, label, color }: { valor: string; label: string; color: string }) {
  return (
    <View style={kpiStyles.box}>
      <Text style={[kpiStyles.valor, { color }]} numberOfLines={1} adjustsFontSizeToFit>{valor}</Text>
      <Text style={kpiStyles.label}>{label}</Text>
    </View>
  );
}

const kpiStyles = StyleSheet.create({
  box: { flex: 1, alignItems: 'center', gap: 2 },
  valor: { fontSize: Typography.lg, fontWeight: Typography.bold },
  label: { fontSize: Typography.xs, color: Colors.textSecondary, textAlign: 'center' },
});

function VistaResumen({ data }: { data: ResumenData }) {
<<<<<<< HEAD
  const variacion = data.variacion_pct ?? null;
  const variacionColor = variacion === null ? Colors.textSecondary : variacion >= 0 ? Colors.secondary : Colors.danger;
  const variacionTxt = variacion === null ? 'Sin datos del período anterior' : `${variacion >= 0 ? '+' : ''}${variacion}% vs. período anterior`;

  const serie = arr(data.serie_7dias);
  const metodos = arr(data.metodos_pago);
  const maxSerie = Math.max(...serie.map((d) => num(d.venta)), 1);
=======
  const variacion = data.variacion_pct;
  const variacionColor = variacion === null ? Colors.textSecondary : variacion >= 0 ? Colors.secondary : Colors.danger;
  const variacionTxt = variacion === null ? 'Sin datos del período anterior' : `${variacion >= 0 ? '+' : ''}${variacion}% vs. período anterior`;

  const maxSerie = Math.max(...data.serie_7dias.map((d) => d.venta), 1);
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
  const colorMetodo: Record<string, string> = {
    'Efectivo': Colors.secondary, 'Yape / Plin': PURPURA, 'Tarjeta': AMBAR, 'Mixto': Colors.gray400,
  };

  return (
    <View style={{ gap: Spacing.base }}>
      {/* Hero */}
      <Card style={[styles.hero]}>
<<<<<<< HEAD
        <Text style={styles.heroLabel}>VENTA TOTAL · {(data.periodo_label || '').split('—')[0].trim().toUpperCase()}</Text>
=======
        <Text style={styles.heroLabel}>VENTA TOTAL · {data.periodo_label.split('—')[0].trim().toUpperCase()}</Text>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
        <Text style={styles.heroValor}>{money(data.venta_total)}</Text>
        <View style={[styles.pill, { backgroundColor: 'rgba(255,255,255,0.12)', alignSelf: 'flex-start' }]}>
          <Text style={[styles.pillTxt, { color: variacion !== null && variacion >= 0 ? '#6EE7B7' : '#FCA5A5' }]}>{variacionTxt}</Text>
        </View>
<<<<<<< HEAD
        <Text style={styles.heroSub}>{num(data.cantidad_transacciones)} transacciones</Text>
=======
        <Text style={styles.heroSub}>{data.cantidad_transacciones} transacciones</Text>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
      </Card>

      <View style={{ flexDirection: 'row', gap: Spacing.md }}>
        <Card style={{ flex: 1 }}><Kpi valor={money(data.ticket_promedio)} label="Ticket promedio" color={Colors.primary} /></Card>
<<<<<<< HEAD
        <Card style={{ flex: 1 }}><Kpi valor={String(num(data.clientes_atendidos))} label="Clientes atendidos" color={Colors.primary} /></Card>
=======
        <Card style={{ flex: 1 }}><Kpi valor={String(data.clientes_atendidos)} label="Clientes atendidos" color={Colors.primary} /></Card>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
      </View>

      <Card>
        <Text style={styles.cardTitle}>Métodos de pago</Text>
        <View style={{ gap: Spacing.sm, marginTop: Spacing.sm }}>
<<<<<<< HEAD
          {metodos.map((m) => (
=======
          {data.metodos_pago.map((m) => (
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
            <View key={m.metodo}>
              <View style={styles.metodoRow}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: Spacing.xs }}>
                  <View style={[styles.dot, { backgroundColor: colorMetodo[m.metodo] || Colors.gray400 }]} />
                  <Text style={styles.metodoNombre}>{m.metodo}</Text>
                </View>
<<<<<<< HEAD
                <Text style={styles.metodoMonto}>{money(m.monto)} · {num(m.pct)}%</Text>
              </View>
              <View style={styles.barTrack}>
                <View style={[styles.barFill, { width: `${num(m.pct)}%`, backgroundColor: colorMetodo[m.metodo] || Colors.gray400 }]} />
=======
                <Text style={styles.metodoMonto}>{money(m.monto)} · {m.pct}%</Text>
              </View>
              <View style={styles.barTrack}>
                <View style={[styles.barFill, { width: `${m.pct}%`, backgroundColor: colorMetodo[m.metodo] || Colors.gray400 }]} />
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
              </View>
            </View>
          ))}
        </View>
      </Card>

      <Card>
        <Text style={styles.cardTitle}>Últimos 7 días</Text>
        <View style={styles.chartRow}>
<<<<<<< HEAD
          {serie.map((d, i) => {
            const h = Math.max((num(d.venta) / maxSerie) * 70, 3);
            const esHoy = i === serie.length - 1;
            let etiqueta = '';
            try {
              etiqueta = new Date(d.fecha + 'T00:00:00').toLocaleDateString('es-PE', { weekday: 'short' }).slice(0, 2);
            } catch {
              etiqueta = '';
            }
            return (
              <View key={d.fecha || i} style={styles.chartCol}>
                <View style={[styles.chartBar, { height: h, backgroundColor: esHoy ? PURPURA : Colors.gray200 }]} />
                <Text style={styles.chartLabel}>{etiqueta}</Text>
=======
          {data.serie_7dias.map((d) => {
            const h = Math.max((d.venta / maxSerie) * 70, 3);
            const esHoy = d.fecha === data.serie_7dias[data.serie_7dias.length - 1].fecha;
            return (
              <View key={d.fecha} style={styles.chartCol}>
                <View style={[styles.chartBar, { height: h, backgroundColor: esHoy ? PURPURA : Colors.gray200 }]} />
                <Text style={styles.chartLabel}>{new Date(d.fecha + 'T00:00:00').toLocaleDateString('es-PE', { weekday: 'short' }).slice(0, 2)}</Text>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
              </View>
            );
          })}
        </View>
      </Card>

      {data.producto_estrella && (
        <Card>
          <Text style={styles.cardTitle}>Producto estrella del período</Text>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginTop: Spacing.sm }}>
            <View style={styles.badge}>
<<<<<<< HEAD
              <Text style={styles.badgeTxt}>{(data.producto_estrella.nombre || '?').slice(0, 2).toUpperCase()}</Text>
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.metodoNombre}>{data.producto_estrella.nombre}</Text>
              <Text style={{ fontSize: Typography.xs, color: Colors.textSecondary }}>{num(data.producto_estrella.unidades).toFixed(0)} unidades vendidas</Text>
=======
              <Text style={styles.badgeTxt}>{data.producto_estrella.nombre.slice(0, 2).toUpperCase()}</Text>
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.metodoNombre}>{data.producto_estrella.nombre}</Text>
              <Text style={{ fontSize: Typography.xs, color: Colors.textSecondary }}>{data.producto_estrella.unidades.toFixed(0)} unidades vendidas</Text>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
            </View>
            <Text style={{ color: Colors.secondary, fontWeight: Typography.bold }}>{money(data.producto_estrella.ingresos)}</Text>
          </View>
        </Card>
      )}
    </View>
  );
}

function VistaFiados({ data }: { data: FiadosData }) {
  const semaforoColor: Record<string, string> = { VERDE: Colors.secondary, AMARILLO: AMBAR, ROJO: Colors.danger };
<<<<<<< HEAD
  const clientes = arr(data.clientes);
=======
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
  return (
    <View style={{ gap: Spacing.base }}>
      <Card style={styles.hero}>
        <Text style={styles.heroLabel}>TOTAL POR COBRAR</Text>
        <Text style={styles.heroValor}>{money(data.total_por_cobrar)}</Text>
<<<<<<< HEAD
        <Text style={styles.heroSub}>{num(data.num_deudores)} clientes con deuda</Text>
      </Card>

      <View style={{ flexDirection: 'row', gap: Spacing.md }}>
        <Card style={{ flex: 1 }}><Kpi valor={String(num(data.en_riesgo))} label="En riesgo (+30 días)" color={Colors.danger} /></Card>
=======
        <Text style={styles.heroSub}>{data.num_deudores} clientes con deuda</Text>
      </Card>

      <View style={{ flexDirection: 'row', gap: Spacing.md }}>
        <Card style={{ flex: 1 }}><Kpi valor={String(data.en_riesgo)} label="En riesgo (+30 días)" color={Colors.danger} /></Card>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
        <Card style={{ flex: 1 }}><Kpi valor={money(data.cobrado_periodo)} label="Cobrado en el período" color={Colors.secondary} /></Card>
      </View>

      <Card>
        <Text style={styles.cardTitle}>Semáforo de riesgo</Text>
        <View style={{ gap: Spacing.xs, marginTop: Spacing.sm }}>
          <View style={styles.leyendaRow}><View style={[styles.dot, { backgroundColor: Colors.secondary }]} /><Text style={styles.leyendaTxt}>Verde — menos de 15 días sin abonos</Text></View>
          <View style={styles.leyendaRow}><View style={[styles.dot, { backgroundColor: AMBAR }]} /><Text style={styles.leyendaTxt}>Amarillo — 15 a 30 días</Text></View>
          <View style={styles.leyendaRow}><View style={[styles.dot, { backgroundColor: Colors.danger }]} /><Text style={styles.leyendaTxt}>Rojo — más de 30 días</Text></View>
        </View>
      </Card>

      <Card padding="none">
<<<<<<< HEAD
        {clientes.length === 0 ? (
          <Text style={{ padding: Spacing.base, color: Colors.textSecondary }}>No hay clientes con deuda pendiente.</Text>
        ) : (
          clientes.map((c, i) => (
            <View key={c.id || i} style={[styles.clienteRow, i < clientes.length - 1 && styles.clienteRowBorder]}>
              <View style={styles.badge}><Text style={styles.badgeTxt}>{(c.nombre || '?').slice(0, 2).toUpperCase()}</Text></View>
              <View style={{ flex: 1 }}>
                <Text style={styles.metodoNombre}>{c.nombre}</Text>
                <Text style={{ fontSize: Typography.xs, color: Colors.textSecondary }}>{num(c.dias_antiguedad)} días sin abonos</Text>
              </View>
              <Text style={{ fontWeight: Typography.bold, color: Colors.textPrimary, marginRight: Spacing.sm }}>{money(c.monto)}</Text>
              <View style={[styles.dot, { backgroundColor: semaforoColor[c.semaforo] || Colors.gray400, width: 12, height: 12, borderRadius: 6 }]} />
=======
        {data.clientes.length === 0 ? (
          <Text style={{ padding: Spacing.base, color: Colors.textSecondary }}>No hay clientes con deuda pendiente.</Text>
        ) : (
          data.clientes.map((c, i) => (
            <View key={c.id} style={[styles.clienteRow, i < data.clientes.length - 1 && styles.clienteRowBorder]}>
              <View style={styles.badge}><Text style={styles.badgeTxt}>{c.nombre.slice(0, 2).toUpperCase()}</Text></View>
              <View style={{ flex: 1 }}>
                <Text style={styles.metodoNombre}>{c.nombre}</Text>
                <Text style={{ fontSize: Typography.xs, color: Colors.textSecondary }}>{c.dias_antiguedad} días sin abonos</Text>
              </View>
              <Text style={{ fontWeight: Typography.bold, color: Colors.textPrimary, marginRight: Spacing.sm }}>{money(c.monto)}</Text>
              <View style={[styles.dot, { backgroundColor: semaforoColor[c.semaforo], width: 12, height: 12, borderRadius: 6 }]} />
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
            </View>
          ))
        )}
      </Card>
    </View>
  );
}

function VistaInventario({ data }: { data: InventarioData }) {
  const abcColor: Record<string, string> = { A: Colors.secondary, B: AMBAR, C: Colors.gray300 };
<<<<<<< HEAD
  const abc = arr(data.abc);
  const alertas = arr(data.alertas);
=======
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
  return (
    <View style={{ gap: Spacing.base }}>
      <Card style={styles.hero}>
        <Text style={styles.heroLabel}>VALOR TOTAL EN STOCK</Text>
        <Text style={styles.heroValor}>{money(data.valor_total_stock)}</Text>
<<<<<<< HEAD
        <Text style={styles.heroSub}>{num(data.total_productos)} productos activos</Text>
      </Card>

      {num(data.productos_criticos) > 0 && (
=======
        <Text style={styles.heroSub}>{data.total_productos} productos activos</Text>
      </Card>

      {data.productos_criticos > 0 && (
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
        <Card style={{ backgroundColor: Colors.dangerLight, borderColor: Colors.danger }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: Spacing.sm }}>
            <Ionicons name="alert-circle" size={moderateScale(28)} color={Colors.danger} />
            <View style={{ flex: 1 }}>
<<<<<<< HEAD
              <Text style={[styles.metodoNombre, { color: Colors.danger }]}>{num(data.productos_criticos)} producto(s) en stock crítico</Text>
=======
              <Text style={[styles.metodoNombre, { color: Colors.danger }]}>{data.productos_criticos} producto(s) en stock crítico</Text>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
              <Text style={{ fontSize: Typography.xs, color: Colors.danger }}>Requieren reposición urgente</Text>
            </View>
          </View>
        </Card>
      )}

<<<<<<< HEAD
      {abc.length > 0 && (
        <Card>
          <Text style={styles.cardTitle}>Clasificación ABC</Text>
          <Text style={{ fontSize: Typography.xs, color: Colors.textSecondary, marginBottom: Spacing.sm }}>Por aporte a la venta del período</Text>
          <View style={styles.abcBar}>
            {abc.map((c) => (
              <View key={c.clase} style={{ width: `${Math.max(num(c.pct_productos), 2)}%`, backgroundColor: abcColor[c.clase] || Colors.gray300, height: '100%' }} />
            ))}
          </View>
          <View style={{ gap: Spacing.xs, marginTop: Spacing.sm }}>
            {abc.map((c) => (
              <View key={c.clase} style={styles.leyendaRow}>
                <View style={[styles.dot, { backgroundColor: abcColor[c.clase] || Colors.gray300 }]} />
                <Text style={styles.leyendaTxt}>{c.clase}: {num(c.pct_productos)}% de productos = {num(c.pct_venta)}% de venta</Text>
              </View>
            ))}
          </View>
        </Card>
      )}

      <Card padding="none">
        <Text style={[styles.cardTitle, { padding: Spacing.base, paddingBottom: 0 }]}>Alertas de stock</Text>
        {alertas.length === 0 ? (
          <Text style={{ padding: Spacing.base, color: Colors.textSecondary }}>Sin alertas de stock por ahora.</Text>
        ) : (
          alertas.map((a, i) => (
            <View key={(a.nombre || '') + i} style={[styles.clienteRow, i < alertas.length - 1 && styles.clienteRowBorder]}>
              <View style={{ flex: 1 }}>
                <Text style={styles.metodoNombre}>{a.nombre}</Text>
                <Text style={{ fontSize: Typography.xs, color: Colors.textSecondary }}>Quedan {num(a.stock).toFixed(1)} · mínimo {num(a.minimo).toFixed(1)}</Text>
=======
      <Card>
        <Text style={styles.cardTitle}>Clasificación ABC</Text>
        <Text style={{ fontSize: Typography.xs, color: Colors.textSecondary, marginBottom: Spacing.sm }}>Por aporte a la venta del período</Text>
        <View style={styles.abcBar}>
          {data.abc.map((c) => (
            <View key={c.clase} style={{ width: `${Math.max(c.pct_productos, 2)}%`, backgroundColor: abcColor[c.clase], height: '100%' }} />
          ))}
        </View>
        <View style={{ gap: Spacing.xs, marginTop: Spacing.sm }}>
          {data.abc.map((c) => (
            <View key={c.clase} style={styles.leyendaRow}>
              <View style={[styles.dot, { backgroundColor: abcColor[c.clase] }]} />
              <Text style={styles.leyendaTxt}>{c.clase}: {c.pct_productos}% de productos = {c.pct_venta}% de venta</Text>
            </View>
          ))}
        </View>
      </Card>

      <Card padding="none">
        <Text style={[styles.cardTitle, { padding: Spacing.base, paddingBottom: 0 }]}>Alertas de stock</Text>
        {data.alertas.length === 0 ? (
          <Text style={{ padding: Spacing.base, color: Colors.textSecondary }}>Sin alertas de stock por ahora.</Text>
        ) : (
          data.alertas.map((a, i) => (
            <View key={a.nombre + i} style={[styles.clienteRow, i < data.alertas.length - 1 && styles.clienteRowBorder]}>
              <View style={{ flex: 1 }}>
                <Text style={styles.metodoNombre}>{a.nombre}</Text>
                <Text style={{ fontSize: Typography.xs, color: Colors.textSecondary }}>Quedan {a.stock.toFixed(1)} · mínimo {a.minimo.toFixed(1)}</Text>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
              </View>
              <View style={[styles.pill, { backgroundColor: a.estado === 'CRITICO' ? Colors.dangerLight : AMBAR_LIGHT }]}>
                <Text style={[styles.pillTxt, { color: a.estado === 'CRITICO' ? Colors.danger : AMBAR }]}>{a.estado}</Text>
              </View>
            </View>
          ))
        )}
      </Card>
    </View>
  );
}

function VistaResultados({ data }: { data: ResultadosData }) {
<<<<<<< HEAD
  const variacion = data.variacion_pct ?? null;
  const variacionColor = variacion === null ? '#CBD5E1' : variacion >= 0 ? '#6EE7B7' : '#FCA5A5';
  const variacionTxt = variacion === null ? 'Sin datos del período anterior' : `${variacion >= 0 ? '+' : ''}${variacion}% vs. período anterior`;
  const tendencia = arr(data.tendencia_6meses);
  const maxTendencia = Math.max(...tendencia.map((t) => Math.abs(num(t.utilidad))), 1);
  const utilidadBruta = num(data.utilidad_bruta);
=======
  const variacion = data.variacion_pct;
  const variacionColor = variacion === null ? '#CBD5E1' : variacion >= 0 ? '#6EE7B7' : '#FCA5A5';
  const variacionTxt = variacion === null ? 'Sin datos del período anterior' : `${variacion >= 0 ? '+' : ''}${variacion}% vs. período anterior`;
  const maxTendencia = Math.max(...data.tendencia_6meses.map((t) => Math.abs(t.utilidad)), 1);
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4

  return (
    <View style={{ gap: Spacing.base }}>
      <Card style={styles.hero}>
<<<<<<< HEAD
        <Text style={styles.heroLabel}>UTILIDAD NETA · {(data.periodo_label || '').split('—')[0].trim().toUpperCase()}</Text>
        <Text style={[styles.heroValor, { color: utilidadBruta >= 0 ? '#6EE7B7' : '#FCA5A5' }]}>{money(data.utilidad_bruta)}</Text>
        <View style={[styles.pill, { backgroundColor: 'rgba(255,255,255,0.12)', alignSelf: 'flex-start' }]}>
          <Text style={[styles.pillTxt, { color: variacionColor }]}>{variacionTxt}</Text>
        </View>
        <Text style={styles.heroSub}>Margen bruto: {data.margen_pct !== null && data.margen_pct !== undefined ? `${data.margen_pct}%` : '—'}</Text>
=======
        <Text style={styles.heroLabel}>UTILIDAD NETA · {data.periodo_label.split('—')[0].trim().toUpperCase()}</Text>
        <Text style={[styles.heroValor, { color: data.utilidad_bruta >= 0 ? '#6EE7B7' : '#FCA5A5' }]}>{money(data.utilidad_bruta)}</Text>
        <View style={[styles.pill, { backgroundColor: 'rgba(255,255,255,0.12)', alignSelf: 'flex-start' }]}>
          <Text style={[styles.pillTxt, { color: variacionColor }]}>{variacionTxt}</Text>
        </View>
        <Text style={styles.heroSub}>Margen bruto: {data.margen_pct !== null ? `${data.margen_pct}%` : '—'}</Text>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
      </Card>

      <Card>
        <Text style={styles.cardTitle}>Estado de resultados</Text>
        <View style={{ gap: Spacing.sm, marginTop: Spacing.sm }}>
          <View style={styles.resultadoRow}>
            <Text style={styles.metodoNombre}>Ingresos por ventas</Text>
            <Text style={{ color: Colors.secondary, fontWeight: Typography.bold }}>{money(data.ingresos)}</Text>
          </View>
          <View style={styles.resultadoRow}>
            <Text style={styles.metodoNombre}>Costo de ventas</Text>
            <Text style={{ color: Colors.danger, fontWeight: Typography.bold }}>-{money(data.costo_ventas)}</Text>
          </View>
          <View style={[styles.resultadoRow, { borderTopWidth: 1, borderTopColor: Colors.border, paddingTop: Spacing.sm }]}>
            <Text style={[styles.metodoNombre, { fontWeight: Typography.bold }]}>Utilidad bruta</Text>
<<<<<<< HEAD
            <Text style={{ color: utilidadBruta >= 0 ? Colors.secondary : Colors.danger, fontWeight: Typography.bold }}>{money(data.utilidad_bruta)}</Text>
=======
            <Text style={{ color: data.utilidad_bruta >= 0 ? Colors.secondary : Colors.danger, fontWeight: Typography.bold }}>{money(data.utilidad_bruta)}</Text>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
          </View>
        </View>
      </Card>

      <Card>
        <Text style={styles.cardTitle}>Tendencia de utilidad</Text>
        <Text style={{ fontSize: Typography.xs, color: Colors.textSecondary, marginBottom: Spacing.sm }}>Últimos 6 meses</Text>
        <View style={styles.chartRow}>
<<<<<<< HEAD
          {tendencia.map((t, i) => {
            const h = Math.max((Math.abs(num(t.utilidad)) / maxTendencia) * 70, 3);
            const esUltimo = i === tendencia.length - 1;
            return (
              <View key={(t.mes || '') + i} style={styles.chartCol}>
=======
          {data.tendencia_6meses.map((t, i) => {
            const h = Math.max((Math.abs(t.utilidad) / maxTendencia) * 70, 3);
            const esUltimo = i === data.tendencia_6meses.length - 1;
            return (
              <View key={t.mes + i} style={styles.chartCol}>
>>>>>>> 19d86d21e4f5081d28e5fc0021d73312c508d0b4
                <View style={[styles.chartBar, { height: h, backgroundColor: esUltimo ? PURPURA : Colors.gray200 }]} />
                <Text style={styles.chartLabel}>{t.mes}</Text>
              </View>
            );
          })}
        </View>
      </Card>

      <Card style={{ backgroundColor: Colors.primaryLight }}>
        <Text style={{ fontSize: Typography.sm, color: Colors.primary }}>
          Cobros de fiado en el período: <Text style={{ fontWeight: Typography.bold }}>{money(data.cobros_fiado)}</Text> (no forma parte del margen).
        </Text>
      </Card>
    </View>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  title: { fontSize: Typography['2xl'], fontWeight: Typography.bold, color: Colors.textPrimary },

  tabsRow: { flexDirection: 'row', paddingHorizontal: Spacing.base, gap: Spacing.sm, marginBottom: Spacing.sm },
  tabBtn: {
    flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 4,
    paddingVertical: Spacing.sm, borderRadius: Radius.md,
    backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border,
  },
  tabBtnActive: { backgroundColor: Colors.primary, borderColor: Colors.primary },
  tabLabel: { fontSize: Typography.xs, fontWeight: Typography.semibold, color: Colors.textSecondary },
  tabLabelActive: { color: Colors.white },

  scroll: { padding: Spacing.base, gap: Spacing.base, paddingBottom: Spacing['3xl'] },

  periodoRow: { flexDirection: 'row', gap: Spacing.sm },
  periodoBtn: {
    flex: 1, alignItems: 'center', paddingVertical: Spacing.sm, borderRadius: Radius.lg,
    backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border,
  },
  periodoBtnActive: { backgroundColor: Colors.primaryDark, borderColor: Colors.primaryDark },
  periodoLabel: { fontSize: Typography.sm, fontWeight: Typography.medium, color: Colors.textSecondary },
  periodoLabelActive: { color: Colors.white },

  hero: { backgroundColor: Colors.primaryDark, borderColor: Colors.primaryDark, gap: Spacing.xs },
  heroLabel: { fontSize: Typography.xs, fontWeight: Typography.semibold, color: '#94A3B8', letterSpacing: 0.5 },
  heroValor: { fontSize: Typography['3xl'], fontWeight: Typography.extrabold, color: Colors.white },
  heroSub: { fontSize: Typography.sm, color: '#CBD5E1', marginTop: 2 },

  pill: { paddingHorizontal: Spacing.sm, paddingVertical: 4, borderRadius: Radius.full, alignSelf: 'flex-start' },
  pillTxt: { fontSize: Typography.xs, fontWeight: Typography.bold },

  cardTitle: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary },

  metodoRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 },
  metodoNombre: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textPrimary },
  metodoMonto: { fontSize: Typography.xs, color: Colors.textSecondary },
  dot: { width: 8, height: 8, borderRadius: 4 },
  barTrack: { height: 8, borderRadius: 4, backgroundColor: Colors.gray100, overflow: 'hidden' },
  barFill: { height: '100%', borderRadius: 4 },

  chartRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end', height: 100, marginTop: Spacing.sm },
  chartCol: { alignItems: 'center', gap: 6, flex: 1 },
  chartBar: { width: '60%', borderRadius: 4, minHeight: 3 },
  chartLabel: { fontSize: 10, color: Colors.textSecondary, textTransform: 'capitalize' },

  badge: { width: 40, height: 40, borderRadius: 20, backgroundColor: Colors.primaryLight, alignItems: 'center', justifyContent: 'center' },
  badgeTxt: { fontSize: Typography.sm, fontWeight: Typography.bold, color: Colors.primary },

  leyendaRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  leyendaTxt: { fontSize: Typography.xs, color: Colors.textSecondary },

  clienteRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, padding: Spacing.base },
  clienteRowBorder: { borderBottomWidth: 1, borderBottomColor: Colors.border },

  abcBar: { flexDirection: 'row', height: 14, borderRadius: 7, overflow: 'hidden', backgroundColor: Colors.gray100 },

  resultadoRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },

  descargaCard: { gap: Spacing.sm },
  descargaTitle: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  descargaSub: { fontSize: Typography.sm, color: Colors.textSecondary },
  btnsRow: { flexDirection: 'row', gap: Spacing.md, marginTop: Spacing.sm },
  formatBtn: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: Spacing.sm, paddingVertical: Spacing.lg, borderRadius: Radius.lg },
  formatLabel: { fontSize: Typography.base, fontWeight: Typography.bold },
});
