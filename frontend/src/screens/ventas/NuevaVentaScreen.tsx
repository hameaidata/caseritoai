/**
 * NuevaVentaScreen — Caja rápida
 *
 * [v2.2] Pago con uno o varios métodos (incluido fiado parcial) y modo "Corregir
 * productos" de una venta ya registrada (param ventaId). Al corregir, el empleado no
 * cambia precios: solo el administrador.
 *
 * Flujo:
 *  1. Busca productos por texto O por voz (micrófono → interpreta IA)
 *  2. Arma el carrito con +/- cantidad y precio editable
 *  3. Selecciona método de pago
 *  4. Al confirmar → descuenta stock + registra venta
 *  5. Si método = Yape o Plin → muestra QR de cobro del negocio
 */
import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  TextInput, ActivityIndicator, Alert, Modal, Image,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { inventarioApi, ventasApi, clientesApi, ItemVozVenta, CandidatoVoz } from '../../services/api';
import { EditorPagos, PagosForm, ClienteSel, pagosIniciales, pagosParaEnviar, errorPagos, ajustarPagos } from '../../components/ventas/EditorPagos';
import { useAuthStore } from '../../store/authStore';
import { useGrabadorVoz } from '../../hooks/useGrabadorVoz';
import { emparejarProducto } from '../../utils/matchProducto';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { soloDecimal } from '../../utils/numeros';
import { Ayuda } from '../../components/common/Ayuda';

// ─── Tipos ────────────────────────────────────────────────────────────────────

interface Producto {
  id: string;
  nombre: string;
  precio_venta: number;
  stock_actual: number;
  unidad_venta: string;
  precio_pendiente?: boolean;  // [v2.2] producto de una compra aún sin precio: no se vende
}

interface Linea {
  producto_id: string | null;
  descripcion: string;
  cantidad: number;
  precio_unitario: number;
  descuento: number;
  unidad: string;
  stock_max: number;
}

// ─── Métodos de pago ──────────────────────────────────────────────────────────

// [v2.2] Los métodos de pago viven en components/ventas/EditorPagos (METODOS_VENTA)

// ─── Componente principal ─────────────────────────────────────────────────────

export default function NuevaVentaScreen() {
  const router = useRouter();
  const { personalizacion, usuario } = useAuthStore();
  const esAdmin = usuario?.es_admin ?? false;
  // [v2.2] Modo corrección: carga la venta y guarda con PUT /ventas/{id}/productos
  const { ventaId } = useLocalSearchParams<{ ventaId?: string }>();
  const corrigiendo = !!ventaId;
  const [ventaCodigo, setVentaCodigo] = useState('');

  const [pagos, setPagos] = useState<PagosForm>(pagosIniciales());
  // [v2.2] Corrección: lo que el cliente ya pagó. Mientras el vendedor no toque el
  // pago a mano, se ajusta solo a la diferencia cuando cambia el total.
  const [pagosOriginales, setPagosOriginales] = useState<{ metodo: string; monto: number }[] | null>(null);
  const [pagosTocados, setPagosTocados] = useState(false);
  const [cliente, setCliente] = useState<ClienteSel | null>(null);
  const metodoPago = pagos.dividido ? 'MIXTO' : pagos.items[0].metodo;
  const [lineas, setLineas] = useState<Linea[]>([]);
  const [notas, setNotas] = useState('');
  const [guardando, setGuardando] = useState(false);

  // Búsqueda de productos
  const [searchProd, setSearchProd] = useState('');
  const [productos, setProductos] = useState<Producto[]>([]);
  const [buscandoProd, setBuscandoProd] = useState(false);
  const [showProdList, setShowProdList] = useState(false);

  // Voz [v2.2]: mantener para hablar (o tocar), corte por silencio, archivo liviano
  const [interpretando, setInterpretando] = useState(false);
  const [ultimaTranscripcion, setUltimaTranscripcion] = useState('');
  // Términos dictados que no se encontraron, con las opciones del servidor
  const [sugerenciasVoz, setSugerenciasVoz] = useState<{ termino: string; cantidad: number; candidatos: CandidatoVoz[] }[]>([]);
  // Término que se está buscando a mano tras la voz: al elegir el producto se aprende el apodo
  const aliasPendienteRef = useRef<string | null>(null);
  const pulsadoEnRef = useRef(0);
  const enviarVozRef = useRef<() => void>(() => {});
  const { grabando, segundos: segundosVoz, iniciar: iniciarVoz, detener: detenerVoz } =
    useGrabadorVoz({ onAutoDetener: () => enviarVozRef.current() });

  // Catálogo precargado (con stock) para emparejar lo dictado por voz sin
  // ida-y-vuelta al servidor por cada producto — clave para que sea rápido.
  const [catalogo, setCatalogo] = useState<Producto[]>([]);
  const catalogoRef = useRef<Producto[]>([]);

  // QR modal post-venta
  const [qrVisible, setQrVisible] = useState(false);
  const [qrBase64, setQrBase64] = useState<string | null>(null);
  const [qrMetodo, setQrMetodo] = useState('');
  // [v2.2] Monto a cobrar por QR = solo la parte de ese método (no el total si se dividió el pago)
  const [qrMonto, setQrMonto] = useState(0);
  const [qrPendientes, setQrPendientes] = useState<{ metodo: string; monto: number; qr: string }[]>([]);
  const [qrOtros, setQrOtros] = useState<{ metodo: string; monto: number }[]>([]);
  const [ventaGuardada, setVentaGuardada] = useState(false);

  // ── Catálogo (precarga para emparejar voz rápido) ────────────────────────────

  const cargarCatalogo = useCallback(async (): Promise<Producto[]> => {
    try {
      const r = await inventarioApi.listarProductos();
      // Las ventas NO están sujetas al stock: se listan todos los productos
      // activos, tengan o no stock registrado. El stock es solo informativo.
      const todos: Producto[] = r.data;
      catalogoRef.current = todos;
      setCatalogo(todos);
      return todos;
    } catch {
      return catalogoRef.current;
    }
  }, []);

  useEffect(() => {
    cargarCatalogo();
  }, [cargarCatalogo]);

  // Recarga el catálogo (precios/stock) al volver a esta pantalla — evita
  // vender con precios o stock desactualizados si algo cambió en otro
  // dispositivo mientras el usuario tenía esta pantalla en segundo plano.
  // No toca el carrito (`lineas`) ya armado.
  useFocusEffect(
    useCallback(() => {
      cargarCatalogo();
    }, [cargarCatalogo])
  );

  // ── Búsqueda de productos ────────────────────────────────────────────────────

  useEffect(() => {
    const t = setTimeout(async () => {
      if (!searchProd.trim()) { aliasPendienteRef.current = null; setProductos([]); setShowProdList(false); return; }
      setBuscandoProd(true);
      try {
        const r = await inventarioApi.listarProductos(searchProd);
        // Sin filtro de stock: se pueden vender productos sin stock registrado.
        setProductos(r.data);
        setShowProdList(true);
      } catch {} finally { setBuscandoProd(false); }
    }, 300);
    return () => clearTimeout(t);
  }, [searchProd]);

  const agregarProducto = useCallback((p: Producto) => {
    if (p.precio_pendiente) {
      Toast.show({ type: 'error', text1: `${p.nombre} aún no tiene precio`, text2: 'El administrador debe ponerlo en Productos sin precio' });
      return;
    }
    // [v2.2] Lo dictado no se encontró y el vendedor eligió el producto a mano: se aprende el apodo
    const alias = aliasPendienteRef.current;
    if (alias) {
      aliasPendienteRef.current = null;
      ventasApi.aprenderVoz(alias, p.id).catch(() => {});
      setSugerenciasVoz(prev => prev.filter(x => x.termino !== alias));
    }
    setLineas(prev => {
      const idx = prev.findIndex(l => l.producto_id === p.id);
      if (idx >= 0) {
        return prev.map((l, i) =>
          i === idx ? { ...l, cantidad: l.cantidad + 1 } : l
        );
      }
      return [...prev, {
        producto_id: p.id,
        descripcion: p.nombre,
        cantidad: 1,
        precio_unitario: parseFloat(String(p.precio_venta)),
        descuento: 0,
        unidad: p.unidad_venta,
        stock_max: p.stock_actual,
      }];
    });
    setSearchProd('');
    setShowProdList(false);
  }, []);

  // Agrega (o suma cantidad si ya está) un producto emparejado al carrito.
  // No se limita a la cantidad en stock: las ventas no están sujetas al stock.
  const agregarLinea = useCallback((p: Producto, cantidad: number) => {
    if (p.precio_pendiente) {
      Toast.show({ type: 'error', text1: `${p.nombre} aún no tiene precio`, text2: 'El administrador debe ponerlo en Productos sin precio' });
      return;
    }
    setLineas(prev => {
      const idx = prev.findIndex(l => l.producto_id === p.id);
      if (idx >= 0) {
        return prev.map((l, i) =>
          i === idx ? { ...l, cantidad: l.cantidad + cantidad } : l
        );
      }
      return [...prev, {
        producto_id: p.id,
        descripcion: p.nombre,
        cantidad,
        precio_unitario: parseFloat(String(p.precio_venta)),
        descuento: 0,
        unidad: p.unidad_venta,
        stock_max: p.stock_actual,
      }];
    });
  }, []);

  // ── Voz ──────────────────────────────────────────────────────────────────────

  // Pulsar: empieza a grabar. Soltar tras mantener (>400 ms): envía (mantener para hablar).
  // Toque corto: sigue grabando hasta otro toque o hasta 1.5 s de silencio (máx. 30 s).
  const alPulsarMic = () => {
    if (interpretando) return;
    if (grabando) { enviarVoz(); return; }
    pulsadoEnRef.current = Date.now();
    iniciarVoz().then(ok => {
      if (!ok) { pulsadoEnRef.current = 0; Toast.show({ type: 'error', text1: 'No se pudo usar el micrófono', text2: 'Revisa el permiso de micrófono' }); }
    });
  };

  const alSoltarMic = () => {
    const desde = pulsadoEnRef.current;
    pulsadoEnRef.current = 0;
    if (desde && Date.now() - desde > 400) enviarVoz();
  };

  const productoPorId = async (id: string): Promise<Producto | undefined> => {
    let p = catalogoRef.current.find(x => x.id === id);
    if (!p) p = (await cargarCatalogo()).find(x => x.id === id);   // producto creado en otro celular
    return p;
  };

  const enviarVoz = async () => {
    const uri = await detenerVoz();
    if (!uri) return;                      // ya se estaba enviando (corte automático + toque)
    setInterpretando(true);
    setSugerenciasVoz([]);
    aliasPendienteRef.current = null;
    try {
      const r = await ventasApi.voz({ uri });
      const items: ItemVozVenta[] = r.data.items || [];
      setUltimaTranscripcion(r.data.texto_original || '');

      if (items.length === 0) {
        Toast.show({ type: 'info', text1: 'No entendí productos en ese audio', text2: r.data.texto_original ? `Escuché: "${r.data.texto_original}"` : 'Habla más cerca del celular', visibilityTime: 3000 });
        return;
      }

      // El servidor ya emparejó (apodos aprendidos, código, nombre); si un servidor antiguo
      // no manda producto_id, se empareja aquí como antes.
      const encontrados: { producto: Producto; cantidad: number }[] = [];
      const pendientes: { termino: string; cantidad: number; candidatos: CandidatoVoz[] }[] = [];
      const catalogo = catalogoRef.current.length ? catalogoRef.current : await cargarCatalogo();
      for (const item of items) {
        const cantidad = item.cantidad || 1;
        let producto: Producto | undefined | null;
        if (item.producto_id) producto = await productoPorId(item.producto_id);
        else if (item.producto_id === undefined) producto = emparejarProducto(item.nombre_buscado, catalogo);
        if (producto) encontrados.push({ producto, cantidad });
        else pendientes.push({ termino: item.nombre_buscado, cantidad, candidatos: item.candidatos || [] });
      }

      encontrados.forEach(({ producto, cantidad }) => agregarLinea(producto, cantidad));
      setSugerenciasVoz(pendientes);
      if (pendientes.length) {
        // Se deja el primer término en el buscador: al elegir el producto se aprende el apodo
        aliasPendienteRef.current = pendientes[0].termino;
        if (!pendientes[0].candidatos.length) setSearchProd(pendientes[0].termino);
      }

      if (encontrados.length > 0) {
        Toast.show({
          type: pendientes.length ? 'info' : 'success',
          text1: `${encontrados.length} producto(s) agregado(s) por voz`,
          text2: pendientes.length ? `Elige: ${pendientes.map(x => x.termino).join(', ')}` : undefined,
          visibilityTime: 2500,
        });
      } else {
        Toast.show({ type: 'info', text1: 'Elige el producto que dijiste', text2: `Escuché: "${r.data.texto_original}"`, visibilityTime: 3000 });
      }
    } catch (e: any) {
      if (e?.manejado) return; // [v2.1] voz agotada: ya se mostró el aviso con su opción
      const lento = e?.code === 'ECONNABORTED';
      Toast.show({ type: 'error', text1: lento ? 'La conexión está lenta' : (e.response?.data?.detail || 'Error al interpretar voz'),
                   text2: lento ? 'Vuelve a dictar o busca el producto' : undefined });
    } finally {
      setInterpretando(false);
    }
  };
  enviarVozRef.current = enviarVoz;

  // "¿Quisiste decir…?": agrega el producto y aprende el apodo para la próxima vez
  const elegirSugerencia = async (termino: string, cantidad: number, c: CandidatoVoz) => {
    const p = await productoPorId(c.producto_id);
    if (!p) return;
    agregarLinea(p, cantidad);
    ventasApi.aprenderVoz(termino, p.id).catch(() => {});
    if (aliasPendienteRef.current === termino) aliasPendienteRef.current = null;
    setSugerenciasVoz(prev => prev.filter(x => x.termino !== termino));
  };

  // ── Controles de carrito ─────────────────────────────────────────────────────

  const actualizarCantidad = (idx: number, val: string) => {
    const n = parseFloat(val);
    if (isNaN(n) || n < 0) return;
    // Sin tope de stock: el vendedor puede vender aunque no haya registrado stock.
    setLineas(prev => prev.map((l, i) =>
      i === idx ? { ...l, cantidad: n } : l
    ));
  };

  const actualizarPrecio = (idx: number, val: string) => {
    const n = parseFloat(val);
    setLineas(prev => prev.map((l, i) =>
      i === idx ? { ...l, precio_unitario: isNaN(n) ? 0 : n } : l
    ));
  };

  const eliminarLinea = (idx: number) => setLineas(prev => prev.filter((_, i) => i !== idx));

  const subtotal = lineas.reduce((s, l) => s + l.cantidad * l.precio_unitario - l.descuento, 0);

  // [v2.2] Al corregir productos: conservar lo ya pagado y cobrar/devolver solo la diferencia
  useEffect(() => {
    if (!corrigiendo || !pagosOriginales || pagosTocados) return;
    setPagos(ajustarPagos(pagosOriginales, Math.round(subtotal * 100) / 100));
  }, [subtotal, pagosOriginales, pagosTocados, corrigiendo]);
  const pagadoAntes = (pagosOriginales || []).reduce((a, p) => a + p.monto, 0);
  const diferencia = Math.round((subtotal - pagadoAntes) * 100) / 100;

  useEffect(() => {
    if (!ventaId) return;
    ventasApi.obtener(ventaId).then(async (r) => {
      const v = r.data;
      setVentaCodigo(v.codigo);
      setLineas(v.detalles.map((d: any) => ({
        producto_id: d.producto_id, descripcion: d.descripcion, cantidad: Number(d.cantidad),
        precio_unitario: Number(d.precio_unitario), descuento: Number(d.descuento || 0), unidad: '', stock_max: 0,
      })));
      const ps = (v.pagos || []).map((p: any) => ({ metodo: p.metodo, monto: Number(p.monto) }));
      setPagosOriginales(ps);
      setPagosTocados(false);
      setPagos(ajustarPagos(ps, Number(v.total)));
      if (v.cliente_id) {
        try { const c = (await clientesApi.obtener(v.cliente_id)).data; setCliente({ id: c.id, nombre: c.nombre }); } catch { /* sin nombre */ }
      }
    }).catch(() => { Toast.show({ type: 'error', text1: 'No se pudo cargar la venta' }); router.back(); });
  }, [ventaId]);

  // ── Guardar venta ────────────────────────────────────────────────────────────

  const guardar = async () => {
    if (lineas.length === 0) {
      Toast.show({ type: 'error', text1: 'Agrega al menos un producto' });
      return;
    }
    const total = Math.round(subtotal * 100) / 100;
    const err = errorPagos(pagos, total, cliente);
    if (err) {
      Toast.show({ type: 'error', text1: err });
      return;
    }
    const partes = pagosParaEnviar(pagos, total);
    const detalles = lineas.map(l => ({
      producto_id: l.producto_id || undefined,
      descripcion: l.descripcion,
      cantidad: l.cantidad,
      precio_unitario: l.precio_unitario,
      descuento: l.descuento,
    }));
    setGuardando(true);
    try {
      if (corrigiendo) {
        await ventasApi.corregirProductos(ventaId!, { detalles, pagos: partes, cliente_id: cliente?.id });
        Toast.show({ type: 'success', text1: 'Venta corregida ✓', text2: `${ventaCodigo} · S/${total.toFixed(2)}` });
        router.back();
        return;
      }
      const soloFiado = partes.every(p => p.metodo === 'FIADO');
      await ventasApi.crear({
        tipo_pago: soloFiado ? 'CREDITO' : 'CONTADO',
        metodo_pago: partes.length === 1 && !soloFiado ? partes[0].metodo : undefined,
        cliente_id: cliente?.id,
        igv: 0,
        notas: notas.trim() || undefined,
        detalles: detalles as any,
        pagos: partes,
      });
      setVentaGuardada(true);

      // Mostrar QR por cada parte pagada con Yape o Plin (con su monto, no el total)
      const sumaDe = (m: string) => Math.round(partes.filter(p => p.metodo === m).reduce((a, p) => a + p.monto, 0) * 100) / 100;
      const colaQr = [
        { metodo: 'Yape', monto: sumaDe('YAPE'), qr: personalizacion.yape_qr_base64 },
        { metodo: 'Plin', monto: sumaDe('PLIN'), qr: personalizacion.plin_qr_base64 },
      ].filter(q => q.monto > 0 && !!q.qr) as { metodo: string; monto: number; qr: string }[];
      const nombres: Record<string, string> = { EFECTIVO: 'Efectivo', YAPE: 'Yape', PLIN: 'Plin', IZIPAY: 'Izipay', TARJETA: 'Tarjeta', FIADO: 'Fiado' };
      setQrOtros(partes.filter(p => !colaQr.some(q => q.metodo.toUpperCase() === p.metodo))
        .map(p => ({ metodo: nombres[p.metodo] || p.metodo, monto: p.monto })));
      if (colaQr.length > 0) {
        const [primero, ...resto] = colaQr;
        setQrBase64(primero.qr);
        setQrMetodo(primero.metodo);
        setQrMonto(primero.monto);
        setQrPendientes(resto);
        setQrVisible(true);
      } else {
        Toast.show({ type: 'success', text1: 'Venta registrada ✓', text2: `S/${subtotal.toFixed(2)} · ${partes.map(p => p.metodo).join(' + ')}` });
        router.back();
      }
    } catch (e: any) {
      Toast.show({ type: 'error', text1: e.response?.data?.detail || 'Error al registrar venta' });
    } finally {
      setGuardando(false);
    }
  };

  const cerrarQR = () => {
    // Si también se pagó con el otro QR (Yape + Plin), se muestra a continuación
    if (qrPendientes.length > 0) {
      const [siguiente, ...resto] = qrPendientes;
      setQrBase64(siguiente.qr);
      setQrMetodo(siguiente.metodo);
      setQrMonto(siguiente.monto);
      setQrPendientes(resto);
      return;
    }
    setQrVisible(false);
    router.back();
  };

  // ── Render ───────────────────────────────────────────────────────────────────

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>

      {/* Modal QR post-venta */}
      <Modal visible={qrVisible} transparent animationType="fade" onRequestClose={cerrarQR}>
        <View style={styles.qrOverlay}>
          <View style={styles.qrCard}>
            <Text style={styles.qrTitle}>Cobrar por {qrMetodo}</Text>
            <Text style={styles.qrMonto}>S/{qrMonto.toFixed(2)}</Text>
            {(qrOtros.length > 0 || qrPendientes.length > 0) && (
              <Text style={styles.qrHint}>
                Total de la venta S/{subtotal.toFixed(2)}
                {qrOtros.map(o => ` · ${o.metodo} S/${o.monto.toFixed(2)}`).join('')}
                {qrPendientes.map(o => ` · ${o.metodo} S/${o.monto.toFixed(2)} (siguiente QR)`).join('')}
              </Text>
            )}
            {qrBase64 && (
              <Image
                source={{ uri: `data:image/png;base64,${qrBase64}` }}
                style={styles.qrImage}
                resizeMode="contain"
              />
            )}
            <Text style={styles.qrHint}>Muestra este QR al cliente para que escanee</Text>
            <TouchableOpacity style={styles.qrCerrarBtn} onPress={cerrarQR}>
              <Text style={styles.qrCerrarText}>
                {qrPendientes.length > 0 ? `Siguiente: QR de ${qrPendientes[0].metodo}` : 'Venta registrada ✓ — Cerrar'}
              </Text>
            </TouchableOpacity>
          </View>
        </View>
      </Modal>

      {/* Header */}
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()} style={styles.back}>
          <Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <View>
          <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.headerTitle, { flexShrink: 1 }]} numberOfLines={2}>{corrigiendo ? `Corregir ${ventaCodigo}` : 'Nueva venta'}</Text><Ayuda id="nuevaVenta" /></View>
          <Text style={styles.headerSub}>{corrigiendo ? (esAdmin ? 'Cantidades, productos y precios' : 'Cantidades y productos · precios del catálogo') : 'Caja rápida'}</Text>
        </View>
        <TouchableOpacity
          onPress={guardar}
          disabled={guardando || lineas.length === 0}
          style={[styles.guardarBtn, (guardando || lineas.length === 0) && { opacity: 0.4 }]}
        >
          {guardando
            ? <ActivityIndicator size="small" color={Colors.white} />
            : <Text style={styles.guardarBtnText}>Cobrar</Text>
          }
        </TouchableOpacity>
      </View>

      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">

        {/* Búsqueda de productos + voz */}
        <View style={styles.searchRow}>
          <View style={[styles.searchBox, { flex: 1 }]}>
            <Ionicons name="search" size={moderateScale(18)} color={Colors.gray400} />
            <TextInput
              style={styles.searchInput}
              placeholder="Buscar producto..."
              placeholderTextColor={Colors.gray400}
              value={searchProd}
              onChangeText={setSearchProd}
              onFocus={() => searchProd && setShowProdList(true)}
            />
            {buscandoProd && <ActivityIndicator size="small" color={Colors.gray400} />}
          </View>

          {/* Micrófono */}
          <TouchableOpacity
            style={[styles.micBtn, grabando && styles.micBtnActivo]}
            onPressIn={alPulsarMic}
            onPressOut={alSoltarMic}
            disabled={interpretando}
            accessibilityLabel={grabando ? 'Detener y enviar' : 'Mantén presionado para dictar la venta'}
          >
            {interpretando
              ? <ActivityIndicator size="small" color={Colors.white} />
              : <Ionicons
                  name={grabando ? 'stop-circle' : 'mic'}
                  size={moderateScale(22)}
                  color={Colors.white}
                />
            }
          </TouchableOpacity>
        </View>

        {!grabando && !interpretando && lineas.length === 0 && (
          <Text style={styles.hintVoz}>🎤 Mantén presionado el micrófono, di la venta y suelta. Ej.: "dos inca kola y medio kilo de arroz"</Text>
        )}
        {grabando && (
          <View style={styles.grabandoBanner}>
            <View style={styles.grabandoDot} />
            <Text style={styles.grabandoText}>Escuchando… {segundosVoz}s · se envía solo al dejar de hablar</Text>
          </View>
        )}
        {interpretando && (
          <View style={styles.grabandoBanner}>
            <ActivityIndicator size="small" color={Colors.primary} />
            <Text style={styles.grabandoText}>Interpretando lo que dijiste...</Text>
          </View>
        )}

        {/* [v2.2] Lo dictado que no se encontró: opciones para elegir (y aprender el apodo) */}
        {!grabando && !interpretando && sugerenciasVoz.filter(x => x.candidatos.length).map(sg => (
          <View key={sg.termino} style={styles.sugerenciaBox}>
            <Text style={styles.sugerenciaTitulo}>¿"{sg.termino}" es…?</Text>
            <View style={styles.sugerenciaFila}>
              {sg.candidatos.map(c => (
                <TouchableOpacity key={c.producto_id} style={styles.sugerenciaChip} onPress={() => elegirSugerencia(sg.termino, sg.cantidad, c)}>
                  <Text style={styles.sugerenciaChipText} numberOfLines={1}>{c.nombre}</Text>
                </TouchableOpacity>
              ))}
              <TouchableOpacity style={styles.sugerenciaChip} onPress={() => { aliasPendienteRef.current = sg.termino; setSearchProd(sg.termino); }}>
                <Ionicons name="search" size={moderateScale(13)} color={Colors.primary} />
              </TouchableOpacity>
            </View>
          </View>
        ))}

        {/* Última transcripción — para verificar qué entendió la IA */}
        {!!ultimaTranscripcion && !grabando && !interpretando && (
          <TouchableOpacity style={styles.transcripcionBox} onPress={() => setUltimaTranscripcion('')}>
            <Ionicons name="mic-outline" size={moderateScale(13)} color={Colors.gray400} />
            <Text style={styles.transcripcionText} numberOfLines={2}>"{ultimaTranscripcion}"</Text>
            <Ionicons name="close" size={moderateScale(14)} color={Colors.gray400} />
          </TouchableOpacity>
        )}

        {/* Dropdown productos */}
        {showProdList && productos.length > 0 && (
          <View style={styles.dropList}>
            {productos.slice(0, 7).map(p => (
              <TouchableOpacity key={p.id} style={[styles.dropItem, p.precio_pendiente && { opacity: 0.5 }]} onPress={() => agregarProducto(p)}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.dropItemText}>{p.precio_pendiente ? '🔒 ' : ''}{p.nombre}</Text>
                  <Text style={styles.dropItemSub}>
                    {p.precio_pendiente ? 'Falta precio de venta — avisa al administrador' : `S/${parseFloat(String(p.precio_venta)).toFixed(2)}`} ·{' '}
                    {p.stock_actual > 0 ? `Stock: ${p.stock_actual} ${p.unidad_venta}` : 'Sin stock registrado'}
                  </Text>
                </View>
                <Ionicons name="add-circle" size={moderateScale(22)} color={Colors.secondary} />
              </TouchableOpacity>
            ))}
          </View>
        )}
        {showProdList && productos.length === 0 && searchProd.length > 0 && !buscandoProd && (
          <View style={styles.dropList}>
            <View style={styles.dropItem}>
              <Text style={styles.dropItemSub}>Sin resultados para "{searchProd}"</Text>
            </View>
          </View>
        )}

        {/* Carrito */}
        {lineas.length > 0 && (
          <View style={styles.carrito}>
            <Text style={styles.sectionTitle}>Carrito ({lineas.length})</Text>
            {lineas.map((l, idx) => (
              <View key={(l.producto_id || l.descripcion) + idx} style={styles.lineaRow}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.lineaNombre} numberOfLines={1}>{l.descripcion}</Text>
                  <View style={styles.lineaControls}>
                    <TouchableOpacity
                      style={styles.cantBtn}
                      onPress={() => {
                        if (l.cantidad <= 1) { eliminarLinea(idx); }
                        else { actualizarCantidad(idx, String(l.cantidad - 1)); }
                      }}
                    >
                      <Ionicons name={l.cantidad <= 1 ? 'trash-outline' : 'remove'} size={moderateScale(14)} color={l.cantidad <= 1 ? Colors.danger : Colors.textPrimary} />
                    </TouchableOpacity>
                    <TextInput
                      style={styles.cantInput}
                      value={String(l.cantidad)}
                      onChangeText={v => actualizarCantidad(idx, soloDecimal(v))}
                      keyboardType="decimal-pad"
                    />
                    <TouchableOpacity
                      style={styles.cantBtn}
                      onPress={() => actualizarCantidad(idx, String(l.cantidad + 1))}
                    >
                      <Ionicons name="add" size={moderateScale(14)} color={Colors.textPrimary} />
                    </TouchableOpacity>
                    <Text style={styles.lineaUnidad}>{l.unidad}</Text>
                    <Text style={styles.lineaX}>×</Text>
                    <TextInput
                      style={[styles.precioInput, corrigiendo && !esAdmin && { opacity: 0.5 }]}
                      value={String(l.precio_unitario)}
                      onChangeText={v => actualizarPrecio(idx, soloDecimal(v))}
                      keyboardType="decimal-pad"
                      editable={!corrigiendo || esAdmin}
                    />
                  </View>
                </View>
                <Text style={styles.lineaSubtotal}>
                  S/{(l.cantidad * l.precio_unitario - l.descuento).toFixed(2)}
                </Text>
              </View>
            ))}
          </View>
        )}

        {/* Total */}
        {lineas.length > 0 && (
          <View style={styles.totalBox}>
            <View style={styles.totalRow}>
              <Text style={styles.totalLabel}>TOTAL</Text>
              <Text style={styles.totalMonto}>S/{subtotal.toFixed(2)}</Text>
            </View>
          </View>
        )}

        {/* [v2.2] Pago: un método (un toque) o dividido; Fiado pide cliente */}
        <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.sectionTitle, { flexShrink: 1 }]} numberOfLines={2}>Pago</Text><Ayuda id="ventaPago" /></View>
        {corrigiendo && pagosOriginales && Math.abs(diferencia) >= 0.01 && (
          <View style={[styles.hintBox, { backgroundColor: diferencia > 0 ? '#16A34A15' : '#A3444415', borderColor: diferencia > 0 ? '#16A34A' : '#A34444' }]}>
            <Ionicons name={diferencia > 0 ? 'add-circle-outline' : 'return-down-back-outline'} size={moderateScale(18)} color={diferencia > 0 ? '#16A34A' : '#A34444'} />
            <Text style={[styles.hintText, { color: diferencia > 0 ? '#16A34A' : '#A34444' }]}>
              Ya pagó S/{pagadoAntes.toFixed(2)} ({pagosOriginales.map((p) => p.metodo.charAt(0) + p.metodo.slice(1).toLowerCase()).join(' + ')}).
              {diferencia > 0 ? ` Cobra la diferencia: S/${diferencia.toFixed(2)}` : ` Devuélvele S/${(-diferencia).toFixed(2)}`}
              {pagosTocados ? '' : ' (ya está calculado abajo; cambia el método si hace falta)'}
            </Text>
          </View>
        )}
        <EditorPagos total={Math.round(subtotal * 100) / 100} valor={pagos}
          onCambiar={(f) => { setPagosTocados(true); setPagos(f); }} cliente={cliente} onCliente={setCliente} />
        {corrigiendo && pagosTocados && pagosOriginales && (
          <TouchableOpacity onPress={() => setPagosTocados(false)}>
            <Text style={{ color: Colors.primary, fontWeight: '700', fontSize: Typography.sm, marginTop: Spacing.xs }}>↺ Volver al cálculo automático (lo ya pagado + la diferencia)</Text>
          </TouchableOpacity>
        )}

        {/* Hint QR */}
        {(metodoPago === 'YAPE' || metodoPago === 'PLIN') && (
          <View style={[styles.hintBox, {
            backgroundColor: metodoPago === 'YAPE' ? '#7C3AED15' : '#0EA5E915',
            borderColor: metodoPago === 'YAPE' ? '#7C3AED' : '#0EA5E9',
          }]}>
            <Ionicons name="qr-code-outline" size={moderateScale(18)} color={metodoPago === 'YAPE' ? '#7C3AED' : '#0EA5E9'} />
            <Text style={[styles.hintText, { color: metodoPago === 'YAPE' ? '#7C3AED' : '#0EA5E9' }]}>
              {metodoPago === 'YAPE'
                ? personalizacion.yape_qr_base64
                  ? 'Se mostrará tu QR de Yape al confirmar el cobro'
                  : 'Sin QR configurado — el admin debe subirlo en el panel'
                : personalizacion.plin_qr_base64
                  ? 'Se mostrará tu QR de Plin al confirmar el cobro'
                  : 'Sin QR configurado — el admin debe subirlo en el panel'
              }
            </Text>
          </View>
        )}

        {/* Notas */}
        <Text style={styles.label}>Notas (opcional)</Text>
        <TextInput
          style={[styles.input, { height: moderateScale(54), textAlignVertical: 'top' }]}
          value={notas}
          onChangeText={setNotas}
          placeholder="Ej: entrega, descuento especial..."
          placeholderTextColor={Colors.gray400}
          multiline
        />

        <View style={{ height: Spacing['4xl'] }} />
      </ScrollView>
    </SafeAreaView>
  );
}

// ─── Helpers ──────────────────────────────────────────────────────────────────


// ─── Estilos ──────────────────────────────────────────────────────────────────

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },

  // Header
  header: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    padding: Spacing.base, borderBottomWidth: 1, borderBottomColor: Colors.border,
    backgroundColor: Colors.white,
  },
  back: { padding: Spacing.xs },
  headerTitle: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary },
  headerSub: { fontSize: Typography.xs, color: Colors.secondary, fontWeight: Typography.medium },
  guardarBtn: {
    backgroundColor: Colors.secondary, paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm, borderRadius: Radius.lg,
    flexDirection: 'row', alignItems: 'center', gap: 4, minWidth: moderateScale(70), justifyContent: 'center',
  },
  guardarBtnText: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.white },

  body: { padding: Spacing.base, gap: Spacing.sm },
  sectionTitle: { fontSize: Typography.sm, fontWeight: Typography.bold, color: Colors.textPrimary, marginTop: Spacing.xs },
  label: { fontSize: Typography.sm, color: Colors.textSecondary, fontWeight: Typography.medium },
  input: {
    backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border,
    borderRadius: Radius.lg, paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm,
    fontSize: Typography.base, color: Colors.textPrimary,
  },

  // Búsqueda + micrófono
  searchRow: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'center' },
  searchBox: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.sm,
    backgroundColor: Colors.white, borderRadius: Radius.lg,
    paddingHorizontal: Spacing.md, borderWidth: 1, borderColor: Colors.border,
    height: moderateScale(48),
  },
  searchInput: { flex: 1, fontSize: Typography.base, color: Colors.textPrimary },
  micBtn: {
    width: moderateScale(48), height: moderateScale(48), borderRadius: Radius.lg,
    backgroundColor: Colors.primary, alignItems: 'center', justifyContent: 'center',
    ...Shadow.sm,
  },
  micBtnActivo: { backgroundColor: Colors.danger },
  hintVoz: { marginTop: Spacing.xs, fontSize: Typography.xs, color: Colors.textSecondary },
  sugerenciaBox: { marginTop: Spacing.sm, padding: Spacing.sm, borderRadius: Radius.md, backgroundColor: Colors.primaryLight },
  sugerenciaTitulo: { fontSize: Typography.sm, color: Colors.textPrimary, fontWeight: Typography.medium, marginBottom: Spacing.xs },
  sugerenciaFila: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.xs },
  sugerenciaChip: { flexDirection: 'row', alignItems: 'center', maxWidth: '100%', paddingHorizontal: Spacing.sm, paddingVertical: 6,
                    borderRadius: Radius.full, backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.primary },
  sugerenciaChipText: { fontSize: Typography.sm, color: Colors.primary },
  grabandoBanner: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.sm,
    backgroundColor: Colors.dangerLight, borderRadius: Radius.md, padding: Spacing.sm,
  },
  grabandoDot: {
    width: 8, height: 8, borderRadius: 4, backgroundColor: Colors.danger,
  },
  grabandoText: { fontSize: Typography.sm, color: Colors.danger, fontWeight: Typography.medium },
  transcripcionBox: {
    flexDirection: 'row', gap: Spacing.xs, alignItems: 'flex-start',
    backgroundColor: Colors.gray100, borderRadius: Radius.md,
    padding: Spacing.sm,
  },
  transcripcionText: { fontSize: Typography.xs, color: Colors.textSecondary, flex: 1, fontStyle: 'italic' },

  // Dropdown
  dropList: {
    backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border,
    borderRadius: Radius.lg, overflow: 'hidden', marginTop: -4, ...Shadow.sm,
  },
  dropItem: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.sm,
    paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm,
    borderBottomWidth: 1, borderBottomColor: Colors.gray100,
  },
  dropItemText: { fontSize: Typography.sm, fontWeight: Typography.medium, color: Colors.textPrimary },
  dropItemSub: { fontSize: Typography.xs, color: Colors.textSecondary, marginTop: 1 },

  // Carrito
  carrito: {
    backgroundColor: Colors.white, borderRadius: Radius.xl,
    borderWidth: 1, borderColor: Colors.border, overflow: 'hidden',
    gap: 0,
  },
  lineaRow: {
    flexDirection: 'row', alignItems: 'center',
    paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm,
    borderBottomWidth: 1, borderBottomColor: Colors.gray100, gap: Spacing.sm,
  },
  lineaNombre: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textPrimary, marginBottom: 4 },
  lineaControls: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs },
  cantBtn: {
    width: moderateScale(28), height: moderateScale(28), borderRadius: Radius.md,
    backgroundColor: Colors.gray100, alignItems: 'center', justifyContent: 'center',
  },
  cantInput: {
    width: moderateScale(40), textAlign: 'center', fontSize: Typography.sm,
    color: Colors.textPrimary, backgroundColor: Colors.background,
    borderRadius: Radius.sm, borderWidth: 1, borderColor: Colors.border, paddingVertical: 2,
  },
  lineaUnidad: { fontSize: Typography.xs, color: Colors.textSecondary },
  lineaX: { fontSize: Typography.sm, color: Colors.gray400 },
  precioInput: {
    width: moderateScale(54), textAlign: 'center', fontSize: Typography.sm,
    color: Colors.textPrimary, backgroundColor: Colors.background,
    borderRadius: Radius.sm, borderWidth: 1, borderColor: Colors.border, paddingVertical: 2,
  },
  lineaSubtotal: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary },

  // Total
  totalBox: {
    backgroundColor: Colors.secondary, borderRadius: Radius.xl,
    padding: Spacing.md, ...Shadow.md,
  },
  totalRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  totalLabel: { fontSize: Typography.base, color: Colors.white + 'CC', fontWeight: Typography.medium },
  totalMonto: { fontSize: Typography['3xl'], fontWeight: Typography.extrabold, color: Colors.white },

  // Métodos de pago
  metodosGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm },
  metodoBtn: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.xs,
    paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm,
    backgroundColor: Colors.white, borderWidth: 1.5, borderColor: Colors.border,
    borderRadius: Radius.lg, position: 'relative',
  },
  metodoBtnText: { fontSize: Typography.sm, color: Colors.textSecondary },
  qrDot: {
    position: 'absolute', top: -5, right: -5,
    backgroundColor: Colors.white, borderRadius: 8, padding: 1,
  },
  hintBox: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.sm,
    borderRadius: Radius.md, padding: Spacing.sm, borderWidth: 1, marginTop: 4,
  },
  hintText: { flex: 1, fontSize: Typography.xs, fontWeight: Typography.medium },

  // QR Modal
  qrOverlay: {
    flex: 1, backgroundColor: 'rgba(0,0,0,0.7)',
    alignItems: 'center', justifyContent: 'center', padding: Spacing.xl,
  },
  qrCard: {
    backgroundColor: Colors.white, borderRadius: Radius.xl,
    padding: Spacing.xl, alignItems: 'center', gap: Spacing.md,
    width: '100%', maxWidth: moderateScale(340), ...Shadow.md,
  },
  qrTitle: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary },
  qrMonto: { fontSize: Typography['3xl'], fontWeight: Typography.extrabold, color: Colors.secondary },
  qrImage: { width: moderateScale(220), height: moderateScale(220) },
  qrHint: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center' },
  qrCerrarBtn: {
    backgroundColor: Colors.secondary, borderRadius: Radius.xl,
    paddingHorizontal: Spacing.xl, paddingVertical: Spacing.md, marginTop: Spacing.sm,
  },
  qrCerrarText: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.white },
});
