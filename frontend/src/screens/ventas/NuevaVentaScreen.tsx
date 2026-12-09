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
import { Audio } from 'expo-av';
import { readAsStringAsync, EncodingType } from 'expo-file-system/legacy'; // [v2] SDK 54: la API clásica pasó a /legacy
import Toast from 'react-native-toast-message';

import { inventarioApi, ventasApi, clientesApi } from '../../services/api';
import { EditorPagos, PagosForm, ClienteSel, pagosIniciales, pagosParaEnviar, errorPagos, ajustarPagos } from '../../components/ventas/EditorPagos';
import { useAuthStore } from '../../store/authStore';
import { solicitarPermisoMicrofono } from '../../services/permisos';
import { VOZ_PRESET } from '../../components/common/BotonVoz';
import { emparejarProducto } from '../../utils/matchProducto';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';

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

  // Voz
  const [grabando, setGrabando] = useState(false);
  const [interpretando, setInterpretando] = useState(false);
  const [ultimaTranscripcion, setUltimaTranscripcion] = useState('');
  const recordingRef = useRef<Audio.Recording | null>(null);

  // Catálogo precargado (con stock) para emparejar lo dictado por voz sin
  // ida-y-vuelta al servidor por cada producto — clave para que sea rápido.
  const [catalogo, setCatalogo] = useState<Producto[]>([]);
  const catalogoRef = useRef<Producto[]>([]);

  // QR modal post-venta
  const [qrVisible, setQrVisible] = useState(false);
  const [qrBase64, setQrBase64] = useState<string | null>(null);
  const [qrMetodo, setQrMetodo] = useState('');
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
      if (!searchProd.trim()) { setProductos([]); setShowProdList(false); return; }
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

  const iniciarGrabacion = async () => {
    try {
      const concedido = await solicitarPermisoMicrofono();
      if (!concedido) { Toast.show({ type: 'error', text1: 'Permiso de micrófono denegado' }); return; }
      await Audio.setAudioModeAsync({ allowsRecordingIOS: true, playsInSilentModeIOS: true });
      // Mismo preset que el módulo de fiados: 44.1kHz mono AAC, afinado para Whisper.
      const recording = new Audio.Recording();
      await recording.prepareToRecordAsync(VOZ_PRESET);
      await recording.startAsync();
      recordingRef.current = recording;
      setGrabando(true);
    } catch {
      Toast.show({ type: 'error', text1: 'Error al iniciar grabación' });
    }
  };

  const detenerGrabacion = async () => {
    if (!recordingRef.current) return;
    setGrabando(false);
    setInterpretando(true);
    try {
      await recordingRef.current.stopAndUnloadAsync();
      const uri = recordingRef.current.getURI();
      recordingRef.current = null;
      if (!uri) throw new Error('Sin URI');

      // Convertir a base64 y pedir la interpretación al backend (Whisper + IA)
      // en paralelo con asegurar que el catálogo esté cargado — así no se pierde
      // tiempo esperando uno y luego el otro.
      const [base64, catalogoInicial] = await Promise.all([
        uriToBase64(uri),
        catalogoRef.current.length > 0 ? Promise.resolve(catalogoRef.current) : cargarCatalogo(),
      ]);
      const r = await ventasApi.interpretarVoz({ audio_base64: base64 });
      const items: { nombre_buscado: string; cantidad: number }[] = r.data.items;
      setUltimaTranscripcion(r.data.texto_original || '');

      if (items.length === 0) {
        Toast.show({ type: 'info', text1: 'No entendí productos en ese audio', text2: r.data.texto_original ? `Escuché: "${r.data.texto_original}"` : undefined, visibilityTime: 3000 });
        return;
      }

      // Si el catálogo no cargó (p. ej. falló la primera petición al abrir la
      // pantalla), reintenta antes de decidir que "no se encontró" nada —
      // evita el falso negativo de decir que no hay match cuando en realidad
      // nunca se pudo comparar contra el inventario.
      let catalogoActual = catalogoInicial;
      if (catalogoActual.length === 0) {
        catalogoActual = await cargarCatalogo();
      }
      if (catalogoActual.length === 0) {
        Toast.show({
          type: 'error',
          text1: 'No se pudo cargar tu inventario',
          text2: 'Revisa tu conexión y vuelve a intentar. Nada se comparó todavía.',
          visibilityTime: 3500,
        });
        return;
      }

      // Emparejamiento local (instantáneo, sin ida-y-vuelta al servidor por item)
      const encontrados: { producto: Producto; cantidad: number }[] = [];
      const noEncontrados: string[] = [];
      for (const item of items) {
        const producto = emparejarProducto(item.nombre_buscado, catalogoActual);
        if (producto) encontrados.push({ producto, cantidad: item.cantidad || 1 });
        else noEncontrados.push(item.nombre_buscado);
      }

      encontrados.forEach(({ producto, cantidad }) => agregarLinea(producto, cantidad));

      if (encontrados.length > 0) {
        Toast.show({
          type: noEncontrados.length ? 'info' : 'success',
          text1: `${encontrados.length} producto(s) agregado(s) por voz`,
          text2: noEncontrados.length ? `No encontrados: ${noEncontrados.join(', ')} — agrégalos con el buscador` : undefined,
          visibilityTime: 3500,
        });
      } else {
        Toast.show({
          type: 'info',
          text1: 'No encontré esos productos en tu inventario',
          text2: `Escuché: "${r.data.texto_original}" — busca "${noEncontrados[0]}" manualmente si el nombre no calza`,
          visibilityTime: 4000,
        });
        setSearchProd(noEncontrados[0] || '');
      }
    } catch (e: any) {
      if (e?.manejado) return; // [v2.1] voz agotada: ya se mostró el aviso con su opción
      Toast.show({ type: 'error', text1: e.response?.data?.detail || 'Error al interpretar voz' });
    } finally {
      setInterpretando(false);
    }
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

      // Mostrar QR si se cobra (todo o una parte) con Yape o Plin y está configurado
      const conQr = partes.find(p => p.metodo === 'YAPE' || p.metodo === 'PLIN')?.metodo;
      if (conQr === 'YAPE' && personalizacion.yape_qr_base64) {
        setQrBase64(personalizacion.yape_qr_base64);
        setQrMetodo('Yape');
        setQrVisible(true);
      } else if (conQr === 'PLIN' && personalizacion.plin_qr_base64) {
        setQrBase64(personalizacion.plin_qr_base64);
        setQrMetodo('Plin');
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
            <Text style={styles.qrMonto}>S/{subtotal.toFixed(2)}</Text>
            {qrBase64 && (
              <Image
                source={{ uri: `data:image/png;base64,${qrBase64}` }}
                style={styles.qrImage}
                resizeMode="contain"
              />
            )}
            <Text style={styles.qrHint}>Muestra este QR al cliente para que escanee</Text>
            <TouchableOpacity style={styles.qrCerrarBtn} onPress={cerrarQR}>
              <Text style={styles.qrCerrarText}>Venta registrada ✓ — Cerrar</Text>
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
          <Text style={styles.headerTitle}>{corrigiendo ? `Corregir ${ventaCodigo}` : 'Nueva venta'}</Text>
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
            onPress={grabando ? detenerGrabacion : iniciarGrabacion}
            disabled={interpretando}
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

        {grabando && (
          <View style={styles.grabandoBanner}>
            <View style={styles.grabandoDot} />
            <Text style={styles.grabandoText}>Grabando... toca detener cuando termines</Text>
          </View>
        )}
        {interpretando && (
          <View style={styles.grabandoBanner}>
            <ActivityIndicator size="small" color={Colors.primary} />
            <Text style={styles.grabandoText}>Interpretando lo que dijiste...</Text>
          </View>
        )}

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
                      onChangeText={v => actualizarCantidad(idx, v)}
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
                      onChangeText={v => actualizarPrecio(idx, v)}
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
        <Text style={styles.sectionTitle}>Pago</Text>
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

async function uriToBase64(uri: string): Promise<string> {
  // En Expo, usamos FileSystem para leer como base64
  return readAsStringAsync(uri, { encoding: EncodingType.Base64 });
}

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
