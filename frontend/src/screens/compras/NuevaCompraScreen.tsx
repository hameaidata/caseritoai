/**
 * [v2.2] Registrar una compra (boleta, factura…) de un proveedor.
 *
 * Es también la pantalla de "Revisar y confirmar": la voz, el XML, la foto/PDF
 * (servicio adicional) o una fila del Excel llenan el formulario y el usuario
 * lo revisa antes de guardar. Arriba se recomienda cargar desde Excel.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity, TextInput, Alert, ActivityIndicator,
  KeyboardAvoidingView, Platform,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import * as DocumentPicker from 'expo-document-picker';
import * as ImagePicker from 'expo-image-picker';
import Toast from 'react-native-toast-message';

import { comprasApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { useCompraBorrador } from '../../store/compraBorradorStore';
import { BotonVoz } from '../../components/common/BotonVoz';
import { Chips } from '../../components/compras/Chips';
import { useCatalogos } from '../../components/compras/useCatalogos';
import { SelectorProducto, ProductoElegido } from '../../components/compras/SelectorProducto';
import { BuscadorProductoLinea } from '../../components/compras/BuscadorProductoLinea';
import { RevisionPrecios, ItemPrecio, DecisionesPrecio } from '../../components/compras/RevisionPrecios';
import { PRESENTACIONES, pluralDe, presentacionDe } from '../../utils/preciosCompra';
import { SelectorFecha } from '../../components/common/SelectorFecha';
import { SelectorProveedor, ProveedorElegido } from '../../components/compras/SelectorProveedor';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { MIME_XLSX, aNumero, compartirArchivo, dinero, fechaAISO, hoyISO, isoAFecha, nombreMedio, sumarDias } from '../../utils/compras';
import { DESTINOS } from '../../types/compras';
import type { BorradorCompra, ConfigCompras, Destino, Origen } from '../../types/compras';
import { soloDecimal, soloEntero } from '../../utils/numeros';
import { Ayuda } from '../../components/common/Ayuda';

interface LineaForm {
  key: string;
  destino: Destino;
  precio: string;                 // precio de venta por unidad (lo pone el administrador)
  precio_actual: number | null;
  costo_actual: number | null;
  nombre_producto: string;        // para "Producto nuevo"
  producto_id: string | null;
  producto_nombre: string | null;
  codigo_proveedor: string;
  descripcion: string;
  presentacion: string;
  cantidad: string;
  factor: string;
  costo: string;
  // [v2.2] registro simple
  stock: number | null;
  ultima: string | null;          // "Última compra: 2 cajas ×24 a S/36 · 12/12"
  buscar: string;                 // texto del buscador de la línea
  detalles: boolean;              // "Más detalles" abierto
  pregunta_factor: boolean;       // producto nuevo en caja/paquete: preguntar cuántas trae
}

const nuevaLinea = (destino: Destino = 'NUEVO'): LineaForm => ({
  key: Math.random().toString(36).slice(2), destino, precio: '', precio_actual: null, costo_actual: null,
  nombre_producto: '', producto_id: null, producto_nombre: null, codigo_proveedor: '',
  descripcion: '', presentacion: '', cantidad: '1', factor: '1', costo: '',
  stock: null, ultima: null, buscar: '', detalles: false, pregunta_factor: false,
});

const txt = (n: number | null | undefined) => (n === null || n === undefined ? '' : String(n));

export default function NuevaCompraScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ proveedorId?: string; proveedorNombre?: string; diasCredito?: string; borrador?: string;
    compraId?: string; comprobante?: string; totalCompra?: string; moneda?: string }>();
  // [v2.2] Modo "agregar productos" a una compra registrada solo con el monto
  const agregarA = params.compraId || null;
  const { usuario } = useAuthStore();
  const esAdmin = usuario?.es_admin ?? false;
  const cat = useCatalogos(usuario?.negocio_id);
  const tomarBorrador = useCompraBorrador((s) => s.tomar);
  const [cfg, setCfg] = useState<ConfigCompras>({ alerta_perdida: true, productos_nuevos: 'BLOQUEADOS', pedir_precio: true });
  useEffect(() => { comprasApi.configuracion().then((r) => setCfg(r.data)).catch(() => {}); }, []);

  const [proveedor, setProveedor] = useState<ProveedorElegido | null>(
    params.proveedorId ? { id: params.proveedorId, nombre: params.proveedorNombre || 'Proveedor', dias_credito: Number(params.diasCredito || 0) } : null);
  const [tipo, setTipo] = useState('BOLETA');
  const [serie, setSerie] = useState('');
  const [numero, setNumero] = useState('');
  const [emision, setEmision] = useState(isoAFecha(hoyISO()));
  const [moneda, setMoneda] = useState<string | null>(null);
  const [tc, setTc] = useState('');
  const [condicion, setCondicion] = useState<'CONTADO' | 'CREDITO'>('CONTADO');
  const [vence, setVence] = useState('');
  const [medio, setMedio] = useState('EFECTIVO');
  const [operacion, setOperacion] = useState('');
  const [total, setTotal] = useState('');
  const [impuesto, setImpuesto] = useState<number | null>(null);
  const [descripcion, setDescripcion] = useState('');
  const [lineas, setLineas] = useState<LineaForm[]>([]);
  const [origen, setOrigen] = useState<Origen>('MANUAL');
  const [transcripcion, setTranscripcion] = useState<string | null>(null);
  const [avisos, setAvisos] = useState<string[]>([]);
  const [yaRegistrada, setYaRegistrada] = useState<string | null>(null);

  const [verProveedores, setVerProveedores] = useState(false);
  const [lineaProducto, setLineaProducto] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);
  const [procesando, setProcesando] = useState<string | null>(null);

  const monedaLocal = cat?.moneda ?? 'PEN';
  const monedaActual = moneda || monedaLocal;
  const extranjera = monedaActual !== monedaLocal;

  // Borrador que llega de la voz, el XML/foto o el Excel
  const lineasDeBorrador = (b: BorradorCompra): LineaForm[] => (b.lineas || []).map((l) => ({
    ...nuevaLinea(), destino: (l.destino || (l.producto_id ? 'INVENTARIO' : 'PENDIENTE')) as Destino,
    producto_id: l.producto_id || null, producto_nombre: l.producto_nombre || (l.producto_id ? '(reconocido)' : null),
    precio_actual: l.precio_venta_actual ?? null, costo_actual: l.costo_actual ?? null, precio: txt(l.precio_venta),
    nombre_producto: l.nombre_producto || '',
    codigo_proveedor: l.codigo_proveedor || '', descripcion: l.descripcion, presentacion: l.presentacion || '',
    cantidad: txt(l.cantidad), factor: txt(l.factor ?? 1), costo: l.costo_unitario ? txt(l.costo_unitario) : '',
    buscar: l.producto_id ? '' : l.descripcion,
  }));

  const aplicarBorrador = (b: BorradorCompra) => {
    if (b.proveedor_id) setProveedor({ id: b.proveedor_id, nombre: b.proveedor?.nombre || proveedor?.nombre || 'Proveedor', ruc: b.proveedor?.ruc });
    else if (b.proveedor) setProveedor({ nombre: b.proveedor.nombre, ruc: b.proveedor.ruc });
    setTipo(b.tipo_comprobante || 'BOLETA');
    setSerie(b.serie || '');
    setNumero(b.numero || '');
    if (b.fecha_emision) setEmision(isoAFecha(b.fecha_emision));
    setMoneda(b.moneda || null);
    setTc(txt(b.tipo_cambio));
    setCondicion(b.condicion || 'CONTADO');
    setVence(isoAFecha(b.fecha_vencimiento));
    if (b.medio_pago) setMedio(b.medio_pago);
    setTotal(txt(b.total));
    setImpuesto(b.impuesto ?? null);
    if (b.descripcion) setDescripcion(b.descripcion);
    setOrigen(b.origen || 'MANUAL');
    setTranscripcion(b.transcripcion_voz || null);
    setAvisos(b.avisos || []);
    setYaRegistrada(b.ya_registrada_id || null);
    setLineas(lineasDeBorrador(b));
  };

  useEffect(() => {
    if (params.borrador === '1') {
      const b = tomarBorrador();
      if (b) aplicarBorrador(b);
    }
  }, []);

  // [v2.2] Aviso en vivo: un proveedor no repite la serie-número (sea boleta, factura u otro)
  const [repetido, setRepetido] = useState<{ compra_id: string; comprobante: string; tipo_comprobante: string; fecha_emision: string | null; total: number } | null>(null);
  useEffect(() => {
    setRepetido(null);
    if (agregarA || !proveedor?.id || !numero.trim()) return;
    const t = setTimeout(() => {
      comprasApi.comprobanteExiste(proveedor.id!, serie.trim() || null, numero.trim())
        .then((r) => setRepetido(r.data?.existe ? r.data : null)).catch(() => {});
    }, 500);
    return () => clearTimeout(t);
  }, [proveedor?.id, serie, numero]);

  // Vencimiento sugerido con los días de crédito del proveedor
  useEffect(() => {
    if (condicion === 'CREDITO' && !vence && proveedor?.dias_credito) {
      const iso = fechaAISO(emision);
      if (iso) setVence(isoAFecha(sumarDias(iso, proveedor.dias_credito)));
    }
  }, [condicion, proveedor]);

  const sumaLineas = useMemo(() => lineas.reduce((a, l) => a + (aNumero(l.cantidad) || 0) * (aNumero(l.costo) || 0), 0), [lineas]);
  const totalNum = aNumero(total) ?? (lineas.length ? Math.round(sumaLineas * 100) / 100 : null);
  const tipoInfo = cat?.comprobantes.find((c) => c.codigo === tipo);
  const impuestoCalc = tipoInfo?.credito_fiscal && totalNum ? (impuesto ?? totalNum - totalNum / (1 + (cat?.tasa_impuesto || 0))) : null;
  const porAsociar = lineas.filter((l) => l.destino === 'PENDIENTE').length;
  const tcNum = extranjera ? (aNumero(tc) || 0) : 1;
  const costoUnidad = (l: LineaForm) => ((aNumero(l.costo) || 0) * tcNum) / (aNumero(l.factor) || 1);

  const cambiarLinea = (key: string, cambios: Partial<LineaForm>) =>
    setLineas((ls) => ls.map((l) => (l.key === key ? { ...l, ...cambios } : l)));

  // [v2.2] Producto del inventario elegido: se llena todo con su última compra
  const elegirProducto = async (key: string, p: ProductoElegido) => {
    const previa = lineas.find((x) => x.key === key);
    const yaTraiaDatos = !!previa?.costo;                      // vino del documento o del dictado: no se pisa
    const base: Partial<LineaForm> = {
      producto_id: p.id, producto_nombre: p.nombre, buscar: '',
      destino: previa?.destino === 'YA_INGRESADO' ? 'YA_INGRESADO' : 'INVENTARIO',
      precio_actual: p.precio_pendiente ? null : Number(p.precio_venta || 0) || null,
      costo_actual: Number(p.costo_promedio || 0) || null, stock: Number(p.stock_actual || 0),
      descripcion: previa?.descripcion || p.nombre,
      factor: previa && previa.factor !== '1' ? previa.factor : String(p.factor_conversion || 1),
    };
    cambiarLinea(key, base);
    try {
      const { data } = await comprasApi.ultimaCompra(p.id, proveedor?.id);
      const u = data?.ultima;
      const prod = data?.producto;
      const cambios: Partial<LineaForm> = {};
      if (prod) {
        cambios.stock = prod.stock_actual;
        cambios.precio_actual = prod.precio_pendiente ? null : prod.precio_venta || null;
        cambios.costo_actual = prod.costo_promedio || null;
      }
      if (u?.fecha) {
        const fecha = isoAFecha(u.fecha).slice(0, 5);
        const pres = u.factor > 1 ? `${pluralDe(u.presentacion || u.unidad_compra)} ×${u.factor}` : pluralDe(u.presentacion);
        cambios.ultima = `Última compra${u.mismo_proveedor ? '' : ` (a ${u.proveedor})`}: ${u.cantidad} ${pres} a ${dinero(u.costo_presentacion, cat)} c/u · ${fecha}`;
        if (!yaTraiaDatos) {
          cambios.factor = String(u.factor || 1);
          cambios.presentacion = u.presentacion || (u.factor > 1 ? u.unidad_compra : '');
          cambios.costo = u.costo_presentacion ? String(Math.round(u.costo_presentacion * 100) / 100) : '';
          if (u.mismo_proveedor && u.descripcion) cambios.descripcion = u.descripcion;
        }
      }
      // [v2.2] código del proveedor automático: el que usa este proveedor; si no hay, el código del producto
      const codigo = u?.codigo_proveedor || prod?.codigo || '';
      if (codigo && !previa?.codigo_proveedor) cambios.codigo_proveedor = String(codigo);
      cambiarLinea(key, cambios);
    } catch { /* sin conexión: queda con los datos del inventario */ }
  };

  const crearNuevo = (key: string, nombre: string) =>
    cambiarLinea(key, { destino: 'NUEVO', nombre_producto: nombre, descripcion: nombre, buscar: '', producto_id: null,
                        producto_nombre: null, precio_actual: null, costo_actual: null, stock: null, ultima: null });

  const agregarLinea = () => setLineas((ls) => [...ls, nuevaLinea('INVENTARIO')]);

  // ── Plantilla Excel ────────────────────────────────────────────────────
  const descargarPlantilla = async () => {
    try {
      Toast.show({ type: 'info', text1: 'Generando plantilla…' });
      const r = await comprasApi.plantillaExcel();
      await compartirArchivo(r.data, 'plantilla_compras_caseritoai.xlsx', MIME_XLSX);
    } catch (e: any) {
      Toast.show({ type: 'error', text1: 'No se pudo generar la plantilla', text2: e?.message });
    }
  };

  // ── Voz ────────────────────────────────────────────────────────────────
  const procesarVoz = async (audio: string) => {
    setProcesando('Entendiendo el dictado…');
    try {
      const r = await comprasApi.interpretarVoz({ audio_base64: audio, proveedor_id: proveedor?.id || null });
      const b: BorradorCompra = { ...r.data, proveedor_id: r.data.proveedor_id || proveedor?.id };
      const yaHayDatos = lineas.length > 0 || !!proveedor;
      if (!yaHayDatos || agregarA) {
        if (agregarA) setLineas((ls) => [...ls, ...lineasDeBorrador(b)]);
        else aplicarBorrador(b);
      } else {
        // [v2.2] lo dictado se SUMA a lo que ya se escribió (no borra nada)
        if (!proveedor && (b.proveedor_id || b.proveedor)) setProveedor(b.proveedor_id
          ? { id: b.proveedor_id, nombre: b.proveedor?.nombre || 'Proveedor' } : { nombre: b.proveedor!.nombre, ruc: b.proveedor!.ruc });
        if (!serie && b.serie) setSerie(b.serie);
        if (!numero && b.numero) setNumero(b.numero);
        if (b.condicion === 'CREDITO') setCondicion('CREDITO');
        setLineas((ls) => [...ls.filter((l) => l.producto_id || l.descripcion || l.buscar || l.costo), ...lineasDeBorrador(b)]);
        setAvisos(b.avisos || []);
        setTranscripcion(b.transcripcion_voz || null);
        if (origen === 'MANUAL') setOrigen('VOZ');
      }
      const n = (b.lineas || []).length;
      Toast.show({ type: n ? 'success' : 'info', text1: n ? `${n} producto(s) dictado(s)` : 'No se entendieron productos',
        text2: n ? 'Revisa cantidades y precios' : 'Di cantidad, producto y precio. Ej: 2 cajas de Inca Kola a 36 soles' });
    } catch (e: any) {
      if (e?.response?.status !== 402) Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'No se pudo interpretar el dictado') });
    } finally { setProcesando(null); }
  };

  // ── Leer documento: XML gratis, foto o PDF = servicio adicional ────────
  const subirDocumento = async (archivo: { uri: string; name: string; mimeType?: string }) => {
    setProcesando('Leyendo el comprobante…');
    try {
      const r = await comprasApi.leerDocumento(archivo, proveedor?.id);
      aplicarBorrador(r.data);
      Toast.show({ type: 'success', text1: 'Comprobante leído', text2: 'Revisa los datos antes de guardar' });
    } catch (e: any) {
      Alert.alert('No se pudo leer', mensajeErrorApi(e, 'Intenta con otro archivo'));
    } finally { setProcesando(null); }
  };

  const elegirXml = async () => {
    const r = await DocumentPicker.getDocumentAsync({ type: ['text/xml', 'application/xml', '*/*'], copyToCacheDirectory: true });
    if (r.canceled || !r.assets?.[0]) return;
    const a = r.assets[0];
    await subirDocumento({ uri: a.uri, name: a.name || 'comprobante.xml', mimeType: a.mimeType || 'text/xml' });
  };

  const solicitarServicio = async () => {
    try {
      await comprasApi.solicitarDocumentos();
      Alert.alert('Solicitud enviada', 'Te escribiremos al correo del negocio con el costo y la activación del servicio.');
    } catch (e: any) {
      Alert.alert('Solicitud', mensajeErrorApi(e, 'No se pudo enviar la solicitud'));
    }
  };

  const elegirFotoOPdf = async (fuente: 'foto' | 'pdf') => {
    let servicio;
    try { servicio = (await comprasApi.servicioDocumentos()).data; } catch { servicio = null; }
    if (!servicio?.activo || servicio.disponibles <= 0) {
      const sinCupo = servicio?.activo && servicio.disponibles <= 0;
      Alert.alert(
        sinCupo ? 'Cupo del mes agotado' : 'Servicio adicional',
        (sinCupo
          ? `Ya usaste los ${servicio?.cupo_mensual} documentos de este mes.`
          : 'Leer boletas y facturas desde una foto o PDF tiene un costo adicional y no está incluido en tu plan.')
          + '\n\nEl XML del comprobante electrónico se lee gratis.',
        [
          { text: 'Cerrar', style: 'cancel' },
          { text: 'Subir XML', onPress: elegirXml },
          ...(esAdmin ? [{ text: 'Solicitar por correo', onPress: solicitarServicio }] : []),
        ],
      );
      return;
    }
    if (fuente === 'foto') {
      const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 0.8 });
      if (r.canceled || !r.assets?.[0]) return;
      const a = r.assets[0];
      await subirDocumento({ uri: a.uri, name: a.fileName || 'boleta.jpg', mimeType: a.mimeType || 'image/jpeg' });
    } else {
      const r = await DocumentPicker.getDocumentAsync({ type: 'application/pdf', copyToCacheDirectory: true });
      if (r.canceled || !r.assets?.[0]) return;
      const a = r.assets[0];
      await subirDocumento({ uri: a.uri, name: a.name || 'comprobante.pdf', mimeType: 'application/pdf' });
    }
  };

  const leerDocumento = () => Alert.alert('Leer comprobante', '¿Qué tienes del comprobante?', [
    { text: 'XML electrónico (gratis)', onPress: elegirXml },
    { text: 'Foto', onPress: () => elegirFotoOPdf('foto') },
    { text: 'PDF', onPress: () => elegirFotoOPdf('pdf') },
    { text: 'Cancelar', style: 'cancel' },
  ]);

  // ── Guardar ────────────────────────────────────────────────────────────
  const guardar = async () => {
    for (const l of lineas) {
      if ((l.destino === 'INVENTARIO' || l.destino === 'YA_INGRESADO') && !l.producto_id)
        return Alert.alert('Productos', `Elige el producto de tu inventario o tócalo como nuevo: "${l.buscar || l.descripcion || 'línea sin producto'}".`);
      if (l.destino === 'NUEVO' && !(l.nombre_producto || l.descripcion).trim())
        return Alert.alert('Productos', 'Escribe el nombre del producto nuevo.');
      if (l.precio.trim() && !(aNumero(l.precio)! > 0)) return Alert.alert('Precio de venta', `Revisa el precio de "${l.descripcion}".`);
    }
    if (agregarA && !lineas.length) return Alert.alert('Productos', 'Agrega al menos un producto.');
    if (!agregarA && repetido) return Alert.alert('Comprobante repetido',
      `${proveedor?.nombre || 'Este proveedor'} ya tiene registrado el ${repetido.comprobante}. Un proveedor no puede emitir dos veces la misma serie y número: revisa el comprobante.`);
    if (agregarA) return revisarPrecios(() => (d) => enviarLineas(d));
    if (!proveedor) return Alert.alert('Falta el proveedor', 'Elige o escribe el proveedor de esta compra.');
    const fEmision = fechaAISO(emision);
    if (!fEmision) return Alert.alert('Fecha de emisión', 'Escríbela como día/mes/año, por ejemplo 29/11/2026.');
    const fVence = condicion === 'CREDITO' && vence.trim() ? fechaAISO(vence) : null;
    if (condicion === 'CREDITO' && vence.trim() && !fVence) return Alert.alert('Fecha de vencimiento', 'Escríbela como día/mes/año.');
    for (const l of lineas) {
      if (!l.descripcion.trim() && !l.producto_id && !l.nombre_producto.trim()) return Alert.alert('Productos', 'Cada producto necesita una descripción.');
      if (!(aNumero(l.cantidad)! > 0)) return Alert.alert('Productos', `Revisa la cantidad de "${l.descripcion || l.producto_nombre}".`);
      if (aNumero(l.costo) === null) return Alert.alert('Productos', `Falta el precio de "${l.descripcion || l.producto_nombre}".`);
    }
    if (!totalNum || totalNum <= 0) return Alert.alert('Total', 'Escribe el total del comprobante o agrega los productos.');
    if (extranjera && !(aNumero(tc)! > 0)) return Alert.alert('Tipo de cambio', `Indica el tipo de cambio de ${monedaActual} a ${monedaLocal}.`);

    const confirmar = () => revisarPrecios(() => (d) => enviar(fEmision, fVence, d));
    if (porAsociar > 0) {
      Alert.alert('Productos sin decidir', `${porAsociar} producto(s) no tienen destino: se guardan pero no suben el stock. Puedes decidirlo después en el detalle de la compra.`,
        [{ text: 'Revisar', style: 'cancel' }, { text: 'Guardar igual', onPress: confirmar }]);
    } else confirmar();
  };

  // [v2.2] Siempre se pregunta el precio de venta antes de guardar
  const [revision, setRevision] = useState<{ items: ItemPrecio[]; seguir: (d: DecisionesPrecio) => void } | null>(null);
  const revisarPrecios = (hacer: () => (d: DecisionesPrecio) => void) => {
    const items: ItemPrecio[] = lineas.filter((l) => l.destino === 'INVENTARIO' || l.destino === 'NUEVO').map((l) => ({
      key: l.key, nombre: l.destino === 'NUEVO' ? (l.nombre_producto || l.descripcion) : (l.producto_nombre && l.producto_nombre !== '(reconocido)' ? l.producto_nombre : l.descripcion),
      nuevo: l.destino === 'NUEVO', costoUnidad: Math.round(costoUnidad(l) * 10000) / 10000,
      costoAnterior: l.costo_actual, precioActual: l.precio_actual, precioEscrito: aNumero(l.precio),
    }));
    const seguir = hacer();
    if (!items.length) return seguir({});
    setRevision({ items, seguir });
  };

  const enviar = async (fEmision: string, fVence: string | null, precios: DecisionesPrecio) => {
    setGuardando(true);
    try {
      const body = {
        ...(proveedor!.id ? { proveedor_id: proveedor!.id } : { proveedor: { nombre: proveedor!.nombre, ruc: proveedor!.ruc || null } }),
        tipo_comprobante: tipo, serie: serie.trim() || null, numero: numero.trim() || null, fecha_emision: fEmision,
        moneda: monedaActual, tipo_cambio: extranjera ? aNumero(tc) : null, condicion,
        fecha_vencimiento: fVence, total: totalNum, impuesto: impuesto ?? undefined,
        medio_pago: condicion === 'CONTADO' ? medio : null, numero_operacion: operacion.trim() || null,
        descripcion: descripcion.trim() || null, origen, transcripcion_voz: transcripcion,
        lineas: lineasBody(precios),
      };
      const r = await comprasApi.registrar(body);
      Toast.show({ type: 'success', text1: 'Compra registrada', text2: `${r.data.comprobante} · ${dinero(r.data.total, cat)}` });
      despuesDeGuardar(r.data);
    } catch (e: any) {
      Alert.alert('No se pudo guardar', mensajeErrorApi(e, 'Revisa los datos e intenta de nuevo'));
    } finally { setGuardando(false); }
  };

  const lineasBody = (precios: DecisionesPrecio) => lineas.map((l) => ({
    destino: l.destino, producto_id: l.destino === 'INVENTARIO' || l.destino === 'YA_INGRESADO' ? l.producto_id : null,
    codigo_proveedor: l.codigo_proveedor.trim() || null,
    descripcion: (l.descripcion || l.nombre_producto || l.producto_nombre || '-').trim(), presentacion: l.presentacion.trim() || null,
    cantidad: aNumero(l.cantidad), factor: aNumero(l.factor) || 1, costo_unitario: aNumero(l.costo),
    precio_venta: l.key in precios ? precios[l.key] : null,
    nombre_producto: l.destino === 'NUEVO' ? (l.nombre_producto || l.descripcion).trim() : null,
  }));

  // Si quedaron productos bloqueados (sin precio), se ofrece ponerles precio de una vez
  const despuesDeGuardar = (compra: any) => {
    const irDetalle = () => router.replace({ pathname: '/compras/[id]', params: { id: compra.id } });
    if (compra.productos_sin_precio > 0) {
      Alert.alert('Productos bloqueados',
        `${compra.productos_sin_precio} producto(s) nuevo(s) quedaron bloqueados para la venta hasta que les pongas precio.`,
        [{ text: 'Después', style: 'cancel', onPress: irDetalle },
         { text: 'Poner precios ahora', onPress: () => router.replace('/precios-pendientes') }]);
    } else irDetalle();
  };

  const enviarLineas = async (precios: DecisionesPrecio) => {
    setGuardando(true);
    try {
      const r = await comprasApi.agregarLineas(agregarA!, lineasBody(precios));
      Toast.show({ type: 'success', text1: 'Productos agregados', text2: 'El inventario ya se actualizó' });
      despuesDeGuardar(r.data);
    } catch (e: any) {
      Alert.alert('No se pudo guardar', mensajeErrorApi(e, 'Revisa los productos'));
    } finally { setGuardando(false); }
  };

  const etiquetaImpuesto = cat?.impuesto ?? 'IGV';

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}><Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} /></TouchableOpacity>
        <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.titulo, { flexShrink: 1 }]} numberOfLines={2}>{agregarA ? 'Agregar productos' : origen === 'MANUAL' ? 'Nueva compra' : 'Revisar y confirmar'}</Text><Ayuda id="nuevaCompra" /></View>
        <View style={{ width: moderateScale(22) }} />
      </View>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
          {agregarA && (
            <View style={styles.banner}>
              <Text style={styles.bannerTexto}>
                Compra {params.comprobante} · total {dinero(aNumero(params.totalCompra || '') || 0, cat, params.moneda || null)}.
                Agrega lo que llegó: los productos deben sumar el total (pon flete o bolsas como "No es mercadería").
              </Text>
              <Text style={[styles.bannerTexto, { marginTop: 4, fontWeight: '700' }]}>Suma actual: {dinero(sumaLineas, cat, params.moneda || null)}</Text>
            </View>
          )}
          {!agregarA && origen === 'MANUAL' && (
            <View style={styles.banner}>
              <Text style={styles.bannerTexto}>💡 Te recomendamos cargar tus compras desde Excel: es más rápido y evita errores.</Text>
              <View style={styles.bannerAcciones}>
                <TouchableOpacity onPress={descargarPlantilla}><Text style={styles.link}>Descargar plantilla</Text></TouchableOpacity>
                <TouchableOpacity onPress={() => router.push('/compras/importar')}><Text style={styles.link}>Importar Excel</Text></TouchableOpacity>
              </View>
            </View>
          )}

          <View style={styles.rapido}>
            <View style={styles.rapidoItem}>
              <BotonVoz onAudioReady={procesarVoz} disabled={!!procesando} onError={(m) => Toast.show({ type: 'error', text1: m })} />
              <Text style={styles.rapidoTexto}>Dictar productos</Text>
            </View>
            <TouchableOpacity style={styles.rapidoItem} onPress={leerDocumento} disabled={!!procesando}>
              <View style={styles.rapidoIcono}><Ionicons name="document-attach-outline" size={26} color={Colors.primary} /></View>
              <Text style={styles.rapidoTexto}>Leer comprobante</Text>
            </TouchableOpacity>
          </View>
          <Text style={[styles.ayuda, { textAlign: 'center' }]}>
            🎤 Mantén presionado y di cantidad, producto y precio. Ej: «2 cajas de Inca Kola de 500 a 36 soles la caja y 5 kilos de azúcar a 4.20». Se agregan a la lista para que los revises.
          </Text>
          {procesando && <View style={styles.procesando}><ActivityIndicator color={Colors.primary} /><Text style={styles.ayuda}>{procesando}</Text></View>}

          {(avisos.length > 0 || yaRegistrada) && (
            <View style={styles.avisos}>
              {avisos.map((a, i) => <Text key={i} style={styles.aviso}>• {a}</Text>)}
              {yaRegistrada && (
                <TouchableOpacity onPress={() => router.push({ pathname: '/compras/[id]', params: { id: yaRegistrada } })}>
                  <Text style={styles.link}>Ver el comprobante ya registrado</Text>
                </TouchableOpacity>
              )}
            </View>
          )}
          {transcripcion ? <Text style={styles.transcripcion}>“{transcripcion}”</Text> : null}

          {!agregarA && <>
          <Text style={styles.seccion}>Proveedor</Text>
          <TouchableOpacity style={styles.selector} onPress={() => setVerProveedores(true)}>
            <Ionicons name="business-outline" size={20} color={Colors.textSecondary} />
            <View style={{ flex: 1 }}>
              <Text style={[styles.selectorTexto, !proveedor && { color: Colors.gray400 }]}>{proveedor?.nombre || 'Elegir proveedor'}</Text>
              {proveedor && <Text style={styles.ayuda}>{proveedor.id ? (proveedor.ruc ? `${cat?.etiqueta_id ?? 'RUC'} ${proveedor.ruc}` : 'Proveedor registrado') : 'Proveedor nuevo: se crea al guardar'}</Text>}
            </View>
            <Ionicons name="chevron-forward" size={18} color={Colors.gray400} />
          </TouchableOpacity>

          <Text style={styles.seccion}>Comprobante</Text>
          <Chips scroll opciones={(cat?.comprobantes || []).filter((c) => c.codigo !== 'NOTA_CREDITO').map((c) => ({ valor: c.codigo, texto: c.nombre }))}
            valor={tipo} onCambiar={setTipo} />
          <View style={styles.fila}>
            <Campo etiqueta="Serie" valor={serie} onCambiar={(v) => setSerie(v.toUpperCase())} placeholder={cat?.pais === 'PE' ? 'F001 / B001' : 'Opcional'} ancho={0.4} mayus />
            <Campo etiqueta="Número" valor={numero} onCambiar={setNumero} placeholder="000123" ancho={0.6} teclado="number-pad" />
          </View>
          {repetido && (
            <TouchableOpacity style={styles.repetido} onPress={() => router.push({ pathname: '/compras/[id]', params: { id: repetido.compra_id } })}>
              <Text style={styles.repetidoTexto}>
                ⚠ {repetido.comprobante} ya está registrado para este proveedor ({(repetido.tipo_comprobante || '').toLowerCase()}
                {repetido.fecha_emision ? ` del ${isoAFecha(repetido.fecha_emision)}` : ''}, {dinero(repetido.total, cat)}). No se puede repetir.
              </Text>
              <Text style={styles.link}>Ver el registrado</Text>
            </TouchableOpacity>
          )}
          <View style={styles.fila}>
            <SelectorFecha etiqueta="Fecha de emisión" valor={fechaAISO(emision)} onCambiar={(iso) => setEmision(isoAFecha(iso))}
              maximo={hoyISO()} ancho={0.5} />
            <View style={{ flex: 0.5 }}>
              <Text style={styles.label}>Moneda</Text>
              <Chips opciones={(cat?.monedas || [monedaLocal]).map((m) => ({ valor: m, texto: m }))} valor={monedaActual} onCambiar={setMoneda} />
            </View>
          </View>
          {extranjera && <Campo etiqueta={`Tipo de cambio (1 ${monedaActual} = ? ${monedaLocal})`} valor={tc} onCambiar={setTc} teclado="decimal-pad" placeholder="3.75" />}

          <Text style={styles.seccion}>Pago</Text>
          <Chips opciones={[{ valor: 'CONTADO', texto: 'Al contado (ya pagado)' }, { valor: 'CREDITO', texto: 'Al crédito (queda debiendo)' }]}
            valor={condicion} onCambiar={(v) => setCondicion(v as 'CONTADO' | 'CREDITO')} />
          {condicion === 'CONTADO' ? (
            <>
              <Chips scroll opciones={(cat?.medios_pago || ['EFECTIVO']).map((m) => ({ valor: m, texto: nombreMedio(m) }))} valor={medio} onCambiar={setMedio} />
              {medio !== 'EFECTIVO' && <Campo etiqueta="N° de operación (opcional)" valor={operacion} onCambiar={setOperacion} />}
            </>
          ) : (
            <SelectorFecha etiqueta="Fecha de vencimiento (cuándo hay que pagar)" valor={fechaAISO(vence)} onCambiar={(iso) => setVence(isoAFecha(iso))}
              opcional placeholder="Sin fecha (opcional)" minimo={fechaAISO(emision)}
              atajos={[{ texto: '+7 días', dias: 7 }, { texto: '+15 días', dias: 15 }, { texto: '+30 días', dias: 30 }]} />
          )}
          </>}

          <View style={styles.encabezadoLineas}>
            <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.seccion, { flexShrink: 1 }]} numberOfLines={2}>Productos ({lineas.length})</Text><Ayuda id="compraProductos" /></View>
            <TouchableOpacity onPress={agregarLinea}><Text style={styles.link}>+ Agregar producto</Text></TouchableOpacity>
          </View>
          {lineas.length === 0 && <Text style={styles.ayuda}>{agregarA ? 'Toca "+ Agregar producto".' : 'Opcional: agrega lo que llegó para que suba el stock y quede en el kárdex con este proveedor. Sin productos, la compra queda en "Compras sin productos" para completarla después.'}</Text>}
          {lineas.map((l, i) => {
            const cu = costoUnidad(l);
            const conProducto = (l.destino === 'INVENTARIO' || l.destino === 'YA_INGRESADO') && !!l.producto_id;
            const buscando = !l.producto_id && (l.destino === 'INVENTARIO' || l.destino === 'YA_INGRESADO' || l.destino === 'PENDIENTE');
            const pres = presentacionDe(l.presentacion);
            const singular = pres ? (pres.valor === '' ? 'unidad' : pres.valor === 'KG' ? 'kilo' : pres.texto.toLowerCase())
              : (l.presentacion || 'unidad').toLowerCase();
            const factorN = aNumero(l.factor) || 1;
            const entran = (aNumero(l.cantidad) || 0) * factorN;
            const perdida = cfg.alerta_perdida && l.destino === 'INVENTARIO' && !!l.precio_actual && cu > 0 && cu >= l.precio_actual;
            const preguntarFactor = l.destino === 'NUEVO' && (l.pregunta_factor || (pres ? pres.factor === null : !!l.presentacion));
            const titulo = buscando ? 'Buscar producto' : l.destino === 'NUEVO' ? 'Producto nuevo'
              : l.destino === 'NO_INVENTARIO' ? 'No es mercadería' : (l.producto_nombre && l.producto_nombre !== '(reconocido)' ? l.producto_nombre : l.descripcion);
            let paso = 1;
            return (
            <View key={l.key} style={[styles.linea, buscando && styles.lineaPendiente, perdida && { borderColor: Colors.danger }]}>
              <View style={styles.lineaCabecera}>
                <Text style={styles.lineaNumero}>{i + 1}</Text>
                <Text style={[styles.lineaProducto, { flex: 1 }]} numberOfLines={2}>{titulo}</Text>
                <TouchableOpacity onPress={() => setLineas((ls) => ls.filter((x) => x.key !== l.key))}>
                  <Ionicons name="trash-outline" size={18} color={Colors.danger} />
                </TouchableOpacity>
              </View>

              {buscando && (
                <>
                  <BuscadorProductoLinea texto={l.buscar} onTexto={(t) => cambiarLinea(l.key, { buscar: t })}
                    onElegir={(p) => elegirProducto(l.key, p)} onNuevo={(n) => crearNuevo(l.key, n)} onVerLista={() => setLineaProducto(l.key)}
                    aviso={l.destino === 'PENDIENTE' && l.descripcion ? `No encontramos «${l.descripcion}» en tu inventario: búscalo con otro nombre o créalo como nuevo.` : null} />
                  <TouchableOpacity onPress={() => cambiarLinea(l.key, { destino: 'NO_INVENTARIO', descripcion: l.buscar || l.descripcion, cantidad: '1', factor: '1' })}>
                    <Text style={[styles.ayuda, { marginTop: Spacing.sm }]}>¿Es flete, bolsas u otro gasto? <Text style={styles.link}>No es mercadería</Text></Text>
                  </TouchableOpacity>
                </>
              )}

              {conProducto && (
                <View style={styles.productoCaja}>
                  <Text style={styles.ayudaFuerte}>
                    {l.stock !== null ? `Stock ${l.stock.toLocaleString('es-PE')} · ` : ''}
                    {l.precio_actual ? `vende a ${dinero(l.precio_actual, cat)}` : 'sin precio de venta'}
                    {l.costo_actual ? ` · costo ${dinero(l.costo_actual, cat)}` : ''}
                  </Text>
                  {l.ultima ? <Text style={styles.ayudaChica}>🕘 {l.ultima}</Text> : <Text style={styles.ayudaChica}>Primera compra de este producto.</Text>}
                  {l.codigo_proveedor ? <Text style={styles.ayudaChica}>Código: {l.codigo_proveedor}</Text> : null}
                  <TouchableOpacity onPress={() => cambiarLinea(l.key, { producto_id: null, producto_nombre: null, ultima: null, stock: null,
                    destino: 'INVENTARIO', buscar: l.producto_nombre && l.producto_nombre !== '(reconocido)' ? l.producto_nombre : l.descripcion })}>
                    <Text style={styles.link}>Cambiar producto</Text>
                  </TouchableOpacity>
                </View>
              )}

              {l.destino === 'NUEVO' && (
                <>
                  <Campo etiqueta={`${paso++}. Nombre del producto`} valor={l.nombre_producto}
                    onCambiar={(v) => cambiarLinea(l.key, { nombre_producto: v, descripcion: l.descripcion && l.descripcion !== l.nombre_producto ? l.descripcion : v })}
                    ayuda="Como lo vas a vender y buscar, con su tamaño. Ej: Inca Kola 500 ml" />
                  <Text style={styles.label}>{paso++}. ¿Cómo llegó?</Text>
                  <Chips scroll opciones={PRESENTACIONES.map((x) => ({ valor: x.valor || 'UND', texto: x.texto }))}
                    valor={pres ? (pres.valor || 'UND') : null}
                    onCambiar={(v) => {
                      const x = PRESENTACIONES.find((pp) => (pp.valor || 'UND') === v)!;
                      cambiarLinea(l.key, { presentacion: x.valor, pregunta_factor: x.factor === null,
                        factor: x.factor !== null ? String(x.factor) : (l.factor === '1' ? '' : l.factor) });
                    }} />
                  <Text style={styles.ayudaChica}>Si llegó en caja o paquete, el stock sube en unidades sueltas.</Text>
                  {preguntarFactor && (
                    <Campo etiqueta={`${paso++}. ¿Cuántas unidades trae cada ${singular}?`} valor={l.factor} teclado="decimal-pad"
                      onCambiar={(v) => cambiarLinea(l.key, { factor: v })} placeholder="24"
                      ayuda={`Las que vendes sueltas. Ej: una ${singular} de Inca Kola 500 ml trae 24 botellas.`} />
                  )}
                </>
              )}

              {(conProducto || l.destino === 'NUEVO') && (
                <>
                  <View style={styles.fila}>
                    <Campo etiqueta={`${l.destino === 'NUEVO' ? `${paso++}. ` : ''}¿Cuántas ${pluralDe(l.presentacion)} llegaron?`} valor={l.cantidad}
                      onCambiar={(v) => cambiarLinea(l.key, { cantidad: v })} teclado="decimal-pad" ancho={0.5} />
                    <Campo etiqueta={`${l.destino === 'NUEVO' ? `${paso++}. ` : ''}Precio por ${singular}`} valor={l.costo}
                      onCambiar={(v) => cambiarLinea(l.key, { costo: v })} teclado="decimal-pad" ancho={0.5} placeholder="0.00" />
                  </View>
                  <Text style={styles.ayudaChica}>
                    {conProducto && l.ultima ? 'Se llenó con la última compra: cámbialo si subió o bajó. ' : 'Lo que pagaste al proveedor por cada una. '}
                    El precio de venta lo decides al guardar.
                  </Text>
                  <View style={[styles.resumen, perdida && { backgroundColor: Colors.dangerLight }]}>
                    <Text style={styles.resumenTexto}>
                      {l.destino === 'YA_INGRESADO' ? 'No mueve el stock' : `Entran ${entran.toLocaleString('es-PE')} unid.`}
                      {cu > 0 ? ` · ${dinero(cu, cat)} c/u` : ''} · Subtotal {dinero((aNumero(l.cantidad) || 0) * (aNumero(l.costo) || 0), cat, monedaActual)}
                    </Text>
                    {perdida && <Text style={[styles.resumenTexto, { color: Colors.danger, fontWeight: '700' }]}>⚠ Cuesta más de lo que lo vendes ({dinero(l.precio_actual!, cat)}).</Text>}
                  </View>
                </>
              )}

              {l.destino === 'NO_INVENTARIO' && (
                <View style={styles.fila}>
                  <Campo etiqueta="¿Qué es?" valor={l.descripcion} onCambiar={(v) => cambiarLinea(l.key, { descripcion: v })} ancho={0.6} placeholder="Flete, bolsas…" />
                  <Campo etiqueta="Monto" valor={l.costo} onCambiar={(v) => cambiarLinea(l.key, { costo: v, cantidad: '1' })} teclado="decimal-pad" ancho={0.4} placeholder="0.00" />
                </View>
              )}

              {!buscando && (
                <TouchableOpacity onPress={() => cambiarLinea(l.key, { detalles: !l.detalles })}>
                  <Text style={[styles.link, { marginTop: 4 }]}>{l.detalles ? '▲ Menos detalles' : '▼ Más detalles (código, presentación, tipo)'}</Text>
                </TouchableOpacity>
              )}
              {!buscando && l.detalles && (
                <View style={styles.detalles}>
                  <Text style={styles.label}>¿Qué hacer con esta línea?</Text>
                  <Chips scroll opciones={DESTINOS.map((d) => ({ valor: d.valor, texto: d.texto }))} valor={l.destino === 'PENDIENTE' ? null : l.destino}
                    onCambiar={(d) => cambiarLinea(l.key, { destino: d, ...(d === 'NUEVO' && !l.nombre_producto ? { nombre_producto: l.descripcion } : {}) })} />
                  <Campo etiqueta="Descripción en la boleta" valor={l.descripcion} onCambiar={(v) => cambiarLinea(l.key, { descripcion: v })}
                    ayuda="Como aparece en el comprobante; ayuda a reconocerlo la próxima vez." />
                  <View style={styles.fila}>
                    <Campo etiqueta="Código del proveedor" valor={l.codigo_proveedor} onCambiar={(v) => cambiarLinea(l.key, { codigo_proveedor: v })} ancho={0.5} />
                    <Campo etiqueta="Presentación" valor={l.presentacion} onCambiar={(v) => cambiarLinea(l.key, { presentacion: v })} placeholder="CAJA" ancho={0.5} />
                  </View>
                  {l.destino !== 'NO_INVENTARIO' && (
                    <Campo etiqueta={`Unidades por ${singular}`} valor={l.factor} onCambiar={(v) => cambiarLinea(l.key, { factor: v })} teclado="decimal-pad"
                      ayuda="Cuántas unidades sueltas entran al stock por cada una que llegó (1 si llegan sueltas)." />
                  )}
                </View>
              )}
            </View>
            );
          })}
          {!agregarA && <>
          <Text style={styles.seccion}>Total</Text>
          <Campo etiqueta={lineas.length ? `Total del comprobante (suma: ${dinero(sumaLineas, cat, monedaActual)})` : 'Total del comprobante'}
            valor={total} onCambiar={(v) => { setTotal(v); setImpuesto(null); }} teclado="decimal-pad"
            placeholder={lineas.length ? sumaLineas.toFixed(2) : '0.00'} />
          {impuestoCalc !== null && (
            <Text style={styles.ayuda}>{etiquetaImpuesto} incluido: {dinero(impuestoCalc, cat, monedaActual)} · da crédito fiscal</Text>
          )}
          <Campo etiqueta="Nota (opcional)" valor={descripcion} onCambiar={setDescripcion} placeholder="Ej. pedido semanal" />
          </>}

          <TouchableOpacity style={[styles.guardar, guardando && { opacity: 0.6 }]} onPress={guardar} disabled={guardando}>
            {guardando ? <ActivityIndicator color={Colors.white} /> : (
              <Text style={styles.guardarTexto}>{agregarA ? `Guardar ${lineas.length} producto(s)` : `Guardar compra${totalNum ? ` · ${dinero(totalNum, cat, monedaActual)}` : ''}`}</Text>
            )}
          </TouchableOpacity>
        </ScrollView>
      </KeyboardAvoidingView>

      <SelectorProveedor visible={verProveedores} etiquetaId={cat?.etiqueta_id ?? 'RUC'} onCerrar={() => setVerProveedores(false)}
        onElegir={(p) => {
          setProveedor(p);
          if (p.dias_credito && condicion === 'CREDITO' && !vence) {
            const iso = fechaAISO(emision);
            if (iso) setVence(isoAFecha(sumarDias(iso, p.dias_credito)));
          }
        }} />
      <SelectorProducto visible={!!lineaProducto} onCerrar={() => setLineaProducto(null)}
        busquedaInicial={(() => { const l = lineas.find((x) => x.key === lineaProducto); return l?.buscar || l?.descripcion; })()}
        onElegir={(p) => elegirProducto(lineaProducto!, p)} />
      <RevisionPrecios visible={!!revision} items={revision?.items || []} dinero={(n) => dinero(n, cat)}
        onCancelar={() => setRevision(null)}
        onConfirmar={(d) => { const seguir = revision!.seguir; setRevision(null); seguir(d); }} />
    </SafeAreaView>
  );
}

function Campo({ etiqueta, valor, onCambiar, placeholder, ancho, teclado, mayus, ayuda }: {
  etiqueta: string; valor: string; onCambiar: (v: string) => void; placeholder?: string; ancho?: number;
  teclado?: 'default' | 'number-pad' | 'decimal-pad'; mayus?: boolean; ayuda?: string;
}) {
  return (
    <View style={[{ marginBottom: Spacing.sm }, ancho ? { flex: ancho } : null]}>
      <Text style={styles.label}>{etiqueta}</Text>
      <TextInput style={styles.input} value={valor} placeholder={placeholder}
        onChangeText={(v) => onCambiar(teclado === 'decimal-pad' ? soloDecimal(v) : teclado === 'number-pad' ? soloEntero(v) : v)}
        placeholderTextColor={Colors.gray400} keyboardType={teclado || 'default'} autoCapitalize={mayus ? 'characters' : 'sentences'} />
      {ayuda ? <Text style={styles.ayudaChica}>{ayuda}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  scroll: { padding: Spacing.md, paddingBottom: Spacing.xl * 2 },
  banner: { backgroundColor: Colors.secondaryLight, borderRadius: Radius.md, padding: Spacing.md, marginBottom: Spacing.md },
  bannerTexto: { fontSize: Typography.sm, color: Colors.textPrimary, lineHeight: 20 },
  bannerAcciones: { flexDirection: 'row', gap: Spacing.lg, marginTop: Spacing.sm },
  link: { color: Colors.primary, fontWeight: '700', fontSize: Typography.sm },
  rapido: { flexDirection: 'row', justifyContent: 'space-around', marginBottom: Spacing.md },
  rapidoItem: { alignItems: 'center', gap: 4 },
  rapidoIcono: { width: 56, height: 56, borderRadius: 28, backgroundColor: Colors.gray100, alignItems: 'center', justifyContent: 'center' },
  rapidoTexto: { fontSize: Typography.sm, color: Colors.textSecondary },
  procesando: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, justifyContent: 'center', marginBottom: Spacing.md },
  avisos: { backgroundColor: Colors.gray100, borderLeftWidth: 3, borderLeftColor: Colors.warning, padding: Spacing.sm, borderRadius: Radius.sm, marginBottom: Spacing.md, gap: 4 },
  aviso: { fontSize: Typography.sm, color: Colors.textPrimary },
  transcripcion: { fontStyle: 'italic', color: Colors.textSecondary, marginBottom: Spacing.md },
  seccion: { fontSize: Typography.base, fontWeight: '700', color: Colors.textPrimary, marginTop: Spacing.md, marginBottom: Spacing.sm },
  selector: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, padding: Spacing.md, borderRadius: Radius.md,
              borderWidth: 1, borderColor: Colors.gray200, backgroundColor: Colors.white },
  selectorTexto: { fontSize: Typography.base, color: Colors.textPrimary, fontWeight: '600' },
  fila: { flexDirection: 'row', gap: Spacing.sm },
  label: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: 4 },
  input: { borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md, paddingHorizontal: Spacing.sm, paddingVertical: 10,
           fontSize: Typography.base, color: Colors.textPrimary, backgroundColor: Colors.white },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: Spacing.sm },
  encabezadoLineas: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  linea: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.sm, borderWidth: 1, borderColor: Colors.gray200, ...Shadow.sm },
  lineaPendiente: { borderColor: Colors.warning },
  selectorProducto: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, padding: Spacing.sm, borderRadius: Radius.md,
                      backgroundColor: Colors.gray100, marginBottom: Spacing.sm },
  precioCaja: { marginTop: Spacing.sm, paddingTop: Spacing.sm, borderTopWidth: 1, borderTopColor: Colors.gray100 },
  lineaCabecera: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginBottom: Spacing.sm },
  lineaNumero: { width: 22, height: 22, borderRadius: 11, backgroundColor: Colors.gray100, textAlign: 'center', lineHeight: 22, fontSize: Typography.sm, color: Colors.textSecondary },
  lineaProducto: { fontSize: Typography.base, fontWeight: '600', color: Colors.textPrimary },
  lineaSubtotal: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'right' },
  repetido: { backgroundColor: Colors.dangerLight, borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.sm, gap: 4 },
  repetidoTexto: { fontSize: Typography.sm, color: Colors.danger, fontWeight: '600' },
  productoCaja: { backgroundColor: Colors.gray100, borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.sm, gap: 2 },
  ayudaFuerte: { fontSize: Typography.sm, color: Colors.textPrimary, fontWeight: '600' },
  ayudaChica: { fontSize: Typography.xs ?? 12, color: Colors.textSecondary, marginTop: 2, marginBottom: 4 },
  resumen: { backgroundColor: Colors.secondaryLight, borderRadius: Radius.sm, padding: Spacing.sm, marginTop: 4 },
  resumenTexto: { fontSize: Typography.sm, color: Colors.textPrimary },
  detalles: { marginTop: Spacing.sm, paddingTop: Spacing.sm, borderTopWidth: 1, borderTopColor: Colors.gray100 },
  guardar: { backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.md, alignItems: 'center', marginTop: Spacing.lg },
  guardarTexto: { color: Colors.white, fontWeight: '700', fontSize: Typography.base },
});
