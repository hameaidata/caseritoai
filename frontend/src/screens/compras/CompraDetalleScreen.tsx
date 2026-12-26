/** [v2.2] Detalle de una compra: comprobante, productos (y asociar los pendientes), pagos y saldo. */
import React, { useCallback, useState } from 'react';
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, Alert, ActivityIndicator, TextInput, Modal } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter, useFocusEffect } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { comprasApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { useCatalogos } from '../../components/compras/useCatalogos';
import { SelectorProducto, ProductoElegido } from '../../components/compras/SelectorProducto';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { ESTADO_COMPRA, aNumero, dinero, isoAFecha, nombreMedio, textoVencimiento } from '../../utils/compras';
import { DESTINOS } from '../../types/compras';
import type { Compra, Destino, LineaResponse } from '../../types/compras';
import { soloDecimal } from '../../utils/numeros';
import { AnularCompraModal } from '../../components/compras/AnularCompraModal';
import { Ayuda } from '../../components/common/Ayuda';

export default function CompraDetalleScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { usuario } = useAuthStore();
  const esAdmin = usuario?.es_admin ?? false;
  const cat = useCatalogos(usuario?.negocio_id);
  const [c, setC] = useState<Compra | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [linea, setLinea] = useState<LineaResponse | null>(null);
  const [producto, setProducto] = useState<ProductoElegido | null>(null);
  const [factor, setFactor] = useState('1');
  const [elegir, setElegir] = useState(false);
  const [destino, setDestino] = useState<Destino>('INVENTARIO');
  const [nuevo, setNuevo] = useState<LineaResponse | null>(null);   // modal "producto nuevo"
  const [nombreNuevo, setNombreNuevo] = useState('');
  const [precioNuevo, setPrecioNuevo] = useState('');

  const cargar = async () => {
    try { setC((await comprasApi.obtener(id)).data); setError(null); }
    catch (e: any) { setError(mensajeErrorApi(e, 'No se pudo cargar la compra')); }
  };
  useFocusEffect(useCallback(() => { cargar(); }, [id]));

  // [v2.2] Anular muestra antes el stock que sale, la deuda que se cancela y el dinero a recuperar
  const [anulando, setAnulando] = useState(false);
  const anular = () => setAnulando(true);

  const resolver = async (l: LineaResponse, data: any, mensaje: string) => {
    try {
      const r = await comprasApi.asociarLinea(id, l.id, data);
      setC(r.data); setLinea(null); setProducto(null); setNuevo(null);
      Toast.show({ type: 'success', text1: mensaje });
    } catch (e: any) { Alert.alert('No se pudo guardar', mensajeErrorApi(e, 'Intenta de nuevo')); }
  };

  const asociar = async () => {
    if (!linea || !producto) return;
    await resolver(linea, { destino, producto_id: producto.id, factor: aNumero(factor) || 1 },
      destino === 'YA_INGRESADO' ? 'Vinculado sin mover el stock' : 'Producto asociado: stock y kárdex actualizados');
  };

  // [v2.2] Qué hacer con una línea pendiente
  const elegirDestino = (l: LineaResponse) => Alert.alert(l.descripcion, '¿Qué es este producto?', [
    ...DESTINOS.map((d) => ({
      text: d.texto,
      onPress: () => {
        if (d.valor === 'NO_INVENTARIO') return resolver(l, { destino: 'NO_INVENTARIO' }, 'Marcado como no mercadería');
        if (d.valor === 'NUEVO') { setNuevo(l); setNombreNuevo(l.descripcion); setPrecioNuevo(''); return; }
        setDestino(d.valor); setLinea(l); setFactor(String(l.factor || 1)); setProducto(null); setElegir(true);
      },
    })),
    { text: 'Cancelar', style: 'cancel' as const },
  ]);

  const noLlevaProductos = () => Alert.alert('Sin productos', 'Esta compra no lleva mercadería (flete, servicio…). Sale de "Compras sin productos".', [
    { text: 'Cancelar', style: 'cancel' },
    { text: 'Confirmar', onPress: async () => {
      try { setC((await comprasApi.marcarInventario(id, 'NO_APLICA')).data); }
      catch (e: any) { Alert.alert('No se pudo guardar', mensajeErrorApi(e, 'Intenta de nuevo')); }
    } },
  ]);

  if (!c) return (
    <SafeAreaView style={styles.safe}>
      {error ? <Text style={styles.error}>{error}</Text> : <ActivityIndicator style={{ marginTop: Spacing.xl }} color={Colors.primary} />}
    </SafeAreaView>
  );
  const est = ESTADO_COMPRA[c.estado];
  const nombreTipo = cat?.comprobantes.find((t) => t.codigo === c.tipo_comprobante)?.nombre ?? 'Comprobante';

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}><Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} /></TouchableOpacity>
        <View style={{ flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center' }}><Text style={[styles.titulo, { flex: 0, flexShrink: 1 }]} numberOfLines={1}>{nombreTipo} {c.comprobante}</Text><Ayuda id="compraDetalle" /></View>
        {esAdmin ? <TouchableOpacity onPress={anular}><Ionicons name="trash-outline" size={20} color={Colors.danger} /></TouchableOpacity> : <View style={{ width: 20 }} />}
      </View>
      <ScrollView contentContainerStyle={styles.scroll}>
        <View style={styles.card}>
          <TouchableOpacity onPress={() => router.push({ pathname: '/proveedores/[id]', params: { id: c.proveedor_id } })}>
            <Text style={styles.proveedor}>{c.proveedor_nombre}</Text>
            {c.proveedor_ruc && <Text style={styles.ayuda}>{cat?.etiqueta_id ?? 'RUC'} {c.proveedor_ruc}</Text>}
          </TouchableOpacity>
          <View style={[styles.badge, { backgroundColor: est.color + '20' }]}><Text style={[styles.badgeTexto, { color: est.color }]}>{est.texto}</Text></View>
          <Fila k="Emisión" v={isoAFecha(c.fecha_emision)} />
          <Fila k="Condición" v={c.condicion === 'CREDITO' ? 'Crédito' : 'Contado'} />
          {c.condicion === 'CREDITO' && <Fila k="Vencimiento" v={c.fecha_vencimiento ? `${isoAFecha(c.fecha_vencimiento)} · ${textoVencimiento(c.dias_para_vencer)}` : 'Sin fecha'} />}
          {c.moneda === 'USD' && <Fila k="Total en USD" v={`${dinero(c.monto_moneda, cat, 'USD')} · T.C. ${c.tipo_cambio}`} />}
          {c.impuesto !== null && <Fila k={`${cat?.impuesto ?? 'IGV'} (crédito fiscal)`} v={dinero(c.impuesto, cat)} />}
          <Fila k="Total" v={dinero(c.total, cat)} fuerte />
          <Fila k="Pagado" v={dinero(c.pagado, cat)} />
          <Fila k="Saldo" v={dinero(c.saldo, cat)} fuerte color={c.saldo > 0 ? Colors.danger : Colors.secondary} />
          <Fila k="Registrada" v={`${new Date(c.created_at).toLocaleString('es-PE')} · ${c.origen === 'MANUAL' ? 'formulario' : (c.origen || '').toLowerCase()}`} />
          {c.descripcion ? <Text style={styles.nota}>{c.descripcion}</Text> : null}
        </View>

        {/* [v2.2] Sincronización con el inventario */}
        {c.inventario_estado === 'PENDIENTE' && c.lineas.length === 0 && (
          <View style={styles.pendiente}>
            <Text style={styles.lineaNombre}>Esta compra aún no está en tu inventario</Text>
            <Text style={styles.ayuda}>Agrega lo que llegó para que suba el stock y el kárdex, o indica que no lleva mercadería.</Text>
            <View style={{ flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.sm }}>
              <TouchableOpacity style={[styles.boton, { flex: 1, marginTop: 0 }]} onPress={() => router.push({ pathname: '/compras/nueva',
                params: { compraId: c.id, comprobante: c.comprobante, totalCompra: String(c.monto_moneda ?? c.total), moneda: c.moneda || '' } })}>
                <Text style={styles.botonTexto}>Agregar productos</Text>
              </TouchableOpacity>
              <TouchableOpacity style={[styles.boton, { flex: 1, marginTop: 0, backgroundColor: Colors.gray400 }]} onPress={noLlevaProductos}>
                <Text style={styles.botonTexto}>No lleva productos</Text>
              </TouchableOpacity>
            </View>
          </View>
        )}
        {c.productos_sin_precio > 0 && (
          <TouchableOpacity style={[styles.pendiente, { borderLeftColor: Colors.warning }]} onPress={() => router.push('/precios-pendientes')}>
            <Text style={styles.lineaNombre}>🔒 {c.productos_sin_precio} producto(s) bloqueado(s) para la venta</Text>
            <Text style={styles.link}>Ponerles precio de venta</Text>
          </TouchableOpacity>
        )}

        {c.saldo > 0 && (
          <TouchableOpacity style={styles.boton} onPress={() => router.push({ pathname: '/compras/pago', params: { proveedorId: c.proveedor_id, proveedorNombre: c.proveedor_nombre, compraId: c.id } })}>
            <Ionicons name="cash-outline" size={18} color={Colors.white} />
            <Text style={styles.botonTexto}>Registrar pago de este comprobante</Text>
          </TouchableOpacity>
        )}

        <Text style={styles.seccion}>Productos ({c.lineas.length})</Text>
        {c.lineas_por_asociar > 0 && <Text style={styles.alerta}>{c.lineas_por_asociar} producto(s) sin decidir: no subieron el stock. Tócalos para elegir qué hacer.</Text>}
        {c.lineas.length === 0 && <Text style={styles.ayuda}>Esta compra se registró sin detalle de productos.</Text>}
        {c.lineas.map((l) => (
          <TouchableOpacity key={l.id} disabled={!l.por_asociar && !l.producto_bloqueado}
            style={[styles.linea, l.por_asociar && { borderColor: Colors.warning }, l.a_perdida && { borderColor: Colors.danger }]}
            onPress={() => (l.por_asociar ? elegirDestino(l) : router.push('/precios-pendientes'))}>
            <Text style={styles.lineaNombre}>{l.producto_bloqueado ? '🔒 ' : ''}{l.producto_nombre || l.descripcion}</Text>
            {l.producto_nombre && l.descripcion !== l.producto_nombre && <Text style={styles.ayuda}>{l.descripcion}</Text>}
            <Text style={styles.ayuda}>
              {l.codigo_proveedor ? `Cód. ${l.codigo_proveedor} · ` : ''}{l.cantidad} {l.presentacion || ''} × {dinero(l.costo_unitario, cat)}
              {' · '}{l.por_asociar ? 'sin decidir (tocar)' : l.destino === 'NO_INVENTARIO' ? 'no es mercadería'
                : l.destino === 'YA_INGRESADO' ? 'ya estaba en el stock' : `+${l.cantidad_stock} unid.${l.destino === 'NUEVO' ? ' (producto nuevo)' : ''}`}
            </Text>
            {l.costo_por_unidad !== null && l.destino !== 'NO_INVENTARIO' && !l.por_asociar && (
              <Text style={[styles.ayuda, l.a_perdida && { color: Colors.danger, fontWeight: '700' }]}>
                Costo por unidad {dinero(l.costo_por_unidad, cat)} · {l.producto_bloqueado ? 'sin precio de venta' : `precio ${dinero(l.precio_venta, cat)}`}
                {l.a_perdida ? ' · ⚠ a pérdida' : ''}
              </Text>
            )}
            <Text style={styles.lineaTotal}>{dinero(l.subtotal, cat)}</Text>
          </TouchableOpacity>
        ))}

        <Text style={styles.seccion}>Pagos aplicados</Text>
        {c.pagos.length === 0 && <Text style={styles.ayuda}>Aún no hay pagos para este comprobante.</Text>}
        {c.pagos.map((p, i) => (
          <View key={i} style={styles.pago}>
            <Text style={styles.lineaNombre}>{isoAFecha(p.fecha)} · {nombreMedio(p.medio_pago)}</Text>
            <Text style={[styles.lineaTotal, { color: Colors.secondary }]}>{dinero(p.monto, cat)}</Text>
          </View>
        ))}
      </ScrollView>

      <SelectorProducto visible={elegir} busquedaInicial={linea?.descripcion} onCerrar={() => setElegir(false)}
        onElegir={(p) => { setProducto(p); setFactor(String(p.factor_conversion || 1)); }} />
      <Modal visible={!!producto && !!linea} transparent animationType="fade" onRequestClose={() => setProducto(null)}>
        <View style={styles.fondo}>
          <View style={styles.dialogo}>
            <Text style={styles.seccion}>{destino === 'YA_INGRESADO' ? 'Ya ingresado como' : 'Asociar a'} {producto?.nombre}</Text>
            <Text style={styles.ayuda}>"{linea?.descripcion}" · {linea?.cantidad} {linea?.presentacion || ''}</Text>
            <Text style={styles.label}>¿Cuántas unidades de venta trae cada una?</Text>
            <TextInput style={styles.input} value={factor} onChangeText={(v) => setFactor(soloDecimal(v))} keyboardType="decimal-pad" />
            <Text style={styles.ayuda}>{destino === 'YA_INGRESADO' ? 'No se mueve el stock: solo se guarda el costo y el proveedor.'
              : `Entrarán ${((linea?.cantidad || 0) * (aNumero(factor) || 1)).toLocaleString('es-PE')} unidades al stock.`}</Text>
            <View style={{ flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.md }}>
              <TouchableOpacity style={[styles.boton, { flex: 1, backgroundColor: Colors.gray400 }]} onPress={() => setProducto(null)}><Text style={styles.botonTexto}>Cancelar</Text></TouchableOpacity>
              <TouchableOpacity style={[styles.boton, { flex: 1 }]} onPress={asociar}><Text style={styles.botonTexto}>Asociar</Text></TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
      <Modal visible={!!nuevo} transparent animationType="fade" onRequestClose={() => setNuevo(null)}>
        <View style={styles.fondo}>
          <View style={styles.dialogo}>
            <Text style={styles.seccion}>Producto nuevo</Text>
            <Text style={styles.label}>Nombre</Text>
            <TextInput style={styles.input} value={nombreNuevo} onChangeText={setNombreNuevo} />
            <Text style={styles.label}>Unidades por presentación</Text>
            <TextInput style={styles.input} value={factor} onChangeText={(v) => setFactor(soloDecimal(v))} keyboardType="decimal-pad" />
            <Text style={styles.label}>Precio de venta por unidad (opcional)</Text>
            <TextInput style={styles.input} value={precioNuevo} onChangeText={(v) => setPrecioNuevo(soloDecimal(v))} keyboardType="decimal-pad" placeholder="Vacío = bloqueado hasta ponerlo" placeholderTextColor={Colors.gray400} />
            {nuevo && <Text style={styles.ayuda}>Costo por unidad: {dinero(nuevo.costo_unitario / (aNumero(factor) || 1), cat)}</Text>}
            <View style={{ flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.md }}>
              <TouchableOpacity style={[styles.boton, { flex: 1, backgroundColor: Colors.gray400 }]} onPress={() => setNuevo(null)}><Text style={styles.botonTexto}>Cancelar</Text></TouchableOpacity>
              <TouchableOpacity style={[styles.boton, { flex: 1 }]} onPress={() => nuevo && resolver(nuevo, {
                destino: 'NUEVO', nombre_producto: nombreNuevo.trim(), factor: aNumero(factor) || 1,
                precio_venta: aNumero(precioNuevo) || undefined }, 'Producto creado en tu inventario')}>
                <Text style={styles.botonTexto}>Crear</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
      <AnularCompraModal compraId={anulando ? id : null} dinero={(n) => dinero(n, cat)}
        onCerrar={() => setAnulando(false)} onAnulada={() => { setAnulando(false); router.back(); }} />
    </SafeAreaView>
  );
}

function Fila({ k, v, fuerte, color }: { k: string; v: string; fuerte?: boolean; color?: string }) {
  return (
    <View style={styles.fila}>
      <Text style={styles.k}>{k}</Text>
      <Text style={[styles.v, fuerte && { fontWeight: '700' }, color ? { color } : null]}>{v}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary, flex: 1, textAlign: 'center' },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl * 2 },
  card: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, ...Shadow.sm },
  proveedor: { fontSize: Typography.lg, fontWeight: '700', color: Colors.primary },
  badge: { alignSelf: 'flex-start', paddingHorizontal: Spacing.sm, paddingVertical: 2, borderRadius: Radius.full, marginVertical: Spacing.sm },
  badgeTexto: { fontSize: Typography.sm, fontWeight: '700' },
  fila: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 4 },
  k: { color: Colors.textSecondary, fontSize: Typography.sm },
  v: { color: Colors.textPrimary, fontSize: Typography.sm, textAlign: 'right', flexShrink: 1, marginLeft: Spacing.md },
  nota: { marginTop: Spacing.sm, color: Colors.textSecondary, fontStyle: 'italic' },
  seccion: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary, marginTop: Spacing.lg, marginBottom: Spacing.sm },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary },
  alerta: { fontSize: Typography.sm, color: Colors.warning, marginBottom: Spacing.sm },
  pendiente: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.md, marginTop: Spacing.md, borderLeftWidth: 3, borderLeftColor: Colors.primary },
  link: { color: Colors.primary, fontWeight: '700', fontSize: Typography.sm, marginTop: 4 },
  error: { color: Colors.danger, margin: Spacing.lg, textAlign: 'center' },
  linea: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.xs, borderWidth: 1, borderColor: Colors.gray100 },
  lineaNombre: { fontSize: Typography.base, fontWeight: '600', color: Colors.textPrimary },
  lineaTotal: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary, textAlign: 'right' },
  pago: { flexDirection: 'row', justifyContent: 'space-between', backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.xs },
  boton: { flexDirection: 'row', gap: Spacing.xs, alignItems: 'center', justifyContent: 'center', backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.sm, marginTop: Spacing.md },
  botonTexto: { color: Colors.white, fontWeight: '700' },
  fondo: { flex: 1, backgroundColor: 'rgba(0,0,0,0.4)', justifyContent: 'center', padding: Spacing.lg },
  dialogo: { backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.lg, width: '100%', maxWidth: 520,
             maxHeight: '90%', alignSelf: 'center' },
  label: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: Spacing.md, marginBottom: 4 },
  input: { borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md, padding: Spacing.sm, fontSize: Typography.base, color: Colors.textPrimary },
});
