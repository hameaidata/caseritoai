/**
 * Pantalla de registro de movimiento (Fiado / Pago / Compra).
 * Flujo: Hablar → IA extrae TODOS los items → Lista editable → Confirmar todos → Guardar
 */
import React, { useState, useEffect, useRef, useMemo } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  TextInput, ActivityIndicator, Alert, Image, Modal,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { clientesApi, proveedoresApi, inventarioApi } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { BotonVoz } from '../../components/common/BotonVoz';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { emparejarProducto, ProductoBase } from '../../utils/matchProducto';
import { sugerirProductos, revisarFiado, indexarCatalogo, ProductoCatalogo } from '../../utils/validarFiado';
import { catalogoEnMemoria, refrescarCatalogo } from '../../services/catalogoCache';
import { EditorPagos, PagosForm, pagosIniciales, pagosParaEnviar, errorPagos, METODOS_VENTA } from '../../components/ventas/EditorPagos';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { soloDecimal } from '../../utils/numeros';
import { Ayuda } from '../../components/common/Ayuda';

type Tipo = 'FIADO' | 'PAGO' | 'COMPRA';

interface ItemEditable {
  descripcion: string;
  monto: string;       // string para poder editar en TextInput
  confianza: string;
  activo: boolean;     // si está marcado para guardar
  // Vínculo opcional a un producto real del inventario (solo aplica a FIADO
  // de cliente): si está vinculado, el fiado descuenta stock automáticamente.
  productoId: string | null;
  productoNombre: string | null;
  stockDisponible: number;
  cantidadProducto: string;   // cantidad del producto vinculado (editable), default '1'
  // [v2.2] Precio de venta del inventario: si el monto lo puso el sistema (no se dijo
  // el precio), al cambiar la cantidad o el producto el monto se recalcula.
  precioUnitario: number | null;
  montoAuto: boolean;
}

const redondear = (n: number) => Math.round(n * 100) / 100;

const soloPositivo = soloDecimal;   // [v2.2] filtro común de campos numéricos

// Alert como promesa: devuelve el índice del botón elegido (cerrar el diálogo = el primero, "Revisar")
const preguntar = (titulo: string, mensaje: string, botones: string[]): Promise<number> =>
  new Promise(resolve => Alert.alert(titulo, mensaje,
    botones.map((text, i) => ({ text, style: i === 0 ? 'cancel' as const : 'default' as const, onPress: () => resolve(i) })),
    { cancelable: true, onDismiss: () => resolve(0) }));

export default function MovimientoScreen() {
  const { id, tipo: tipoParam, entidad = 'cliente', saldoActual } = useLocalSearchParams<{
    id: string; tipo: Tipo; entidad?: string; saldoActual?: string;
  }>();
  const router = useRouter();

  const [items, setItems] = useState<ItemEditable[]>([]);
  const [transcripcion, setTranscripcion] = useState('');
  const [cargandoVoz, setCargandoVoz] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [modoManual, setModoManual] = useState(false);

  const esProveedor = entidad === 'proveedor';
  // Solo un FIADO a un cliente consume stock — un PAGO o una COMPRA a proveedor no.
  const esFiadoCliente = tipoParam === 'FIADO' && !esProveedor;
  const tipoLabel = tipoParam === 'FIADO' ? 'Fiado' : tipoParam === 'PAGO' ? 'Pago recibido' : 'Compra';
  // [v2.2] Cobro a cliente: el pago no puede pasar de la deuda (la bodega no le debe al cliente)
  const esCobroCliente = tipoParam === 'PAGO' && !esProveedor;
  const [deudaCliente, setDeudaCliente] = useState<number | null>(
    esCobroCliente && saldoActual !== undefined && saldoActual !== '' ? parseFloat(saldoActual) : null);
  useEffect(() => {
    if (!esCobroCliente) return;
    // [v2.2] El cobro a clientes tiene su propia pantalla, más simple
    router.replace({ pathname: '/clientes/[id]/cobro', params: { id } });
  }, [esCobroCliente, id]);
  const colorTipo = tipoParam === 'PAGO' ? Colors.secondary : tipoParam === 'FIADO' ? Colors.danger : Colors.warning;

  // Catálogo de inventario para vincular productos a los fiados (opcional,
  // nunca bloquea el registro si no hay match o no está en inventario).
  // [v2.2] Arranca con la copia en memoria (instantáneo) y se refresca en segundo plano
  const [catalogo, setCatalogo] = useState<ProductoBase[]>(() => catalogoEnMemoria());
  const catalogoRef = useRef<ProductoBase[]>(catalogoEnMemoria());
  // Nombres normalizados una sola vez: el autocompletado no recalcula nada por tecla
  const indiceCatalogo = useMemo(() => indexarCatalogo(catalogo as ProductoCatalogo[]), [catalogo]);
  const [buscandoIdx, setBuscandoIdx] = useState<number | null>(null);
  const [busquedaProducto, setBusquedaProducto] = useState('');
  // [v2.2] Autocompletado: ítem cuya descripción se está escribiendo
  const [sugerirIdx, setSugerirIdx] = useState<number | null>(null);

  useEffect(() => {
    if (!esFiadoCliente) return;
    refrescarCatalogo(true).then(lista => {
      catalogoRef.current = lista;
      setCatalogo(lista);
    });
  }, [esFiadoCliente]);

  // QR de cobro (Yape/Plin) — para mostrar al cliente cuando viene a pagar
  const { personalizacion } = useAuthStore();
  const [qrVisible, setQrVisible] = useState(false);
  const [qrTipo, setQrTipo] = useState<'yape' | 'plin'>('yape');
  // [v2.2] Cobro con uno o varios métodos (igual que en ventas)
  const [pagosCobro, setPagosCobro] = useState<PagosForm>(pagosIniciales('EFECTIVO'));
  const [qrMonto, setQrMonto] = useState<number | null>(null);          // monto a cobrar por QR tras guardar
  const [qrCola, setQrCola] = useState<{ tipo: 'yape' | 'plin'; monto: number }[]>([]);
  const [salirAlCerrarQr, setSalirAlCerrarQr] = useState(false);

  const procesarAudio = async (audioBase64: string) => {
    if (!audioBase64) return;
    setCargandoVoz(true);
    setItems([]);          // limpiar items anteriores de inmediato
    try {
      const api = esProveedor ? proveedoresApi : clientesApi;
      const res = await api.interpretarVoz({ audio_base64: audioBase64 });
      const data = res.data;

      setTranscripcion(data.transcripcion || '');
      const nuevosItems: ItemEditable[] = (data.items || []).map((item: any) => {
        const base: ItemEditable = {
          descripcion: item.descripcion || '',
          monto: Math.abs(Number(item.monto)) > 0 ? String(Math.abs(Number(item.monto))) : '',
          confianza: item.confianza || 'baja',
          activo: true,
          productoId: null,
          productoNombre: null,
          stockDisponible: 0,
          cantidadProducto: '1',
          precioUnitario: null,
          montoAuto: false,
        };
        // [v2.2] El servidor ya reconoció el producto (apodos, código, nombre) y, si no se
        // dijo el precio, puso el precio de venta × cantidad.
        if (esFiadoCliente && item.producto_id) {
          const enCatalogo = catalogoRef.current.find(p => p.id === item.producto_id);
          const cantidad = Math.abs(Number(item.cantidad)) || 1;
          const precio = item.precio_unitario != null ? Number(item.precio_unitario) : (enCatalogo ? Number(enCatalogo.precio_venta) : null);
          base.productoId = item.producto_id;
          base.productoNombre = item.producto_nombre || enCatalogo?.nombre || base.descripcion;
          base.stockDisponible = enCatalogo?.stock_actual ?? 0;
          base.cantidadProducto = String(cantidad);
          base.precioUnitario = precio;
          base.montoAuto = precio != null && Number(item.monto) === redondear(precio * cantidad);
          return base;
        }
        // Intenta vincular automáticamente contra el inventario (solo fiados de cliente)
        if (esFiadoCliente && base.descripcion && item.producto_id === undefined) {
          const match = emparejarProducto(base.descripcion, catalogoRef.current);
          if (match) {
            base.productoId = match.id;
            base.productoNombre = match.nombre;
            base.stockDisponible = match.stock_actual;
            base.precioUnitario = Number(match.precio_venta) || null;
            if (!base.monto && base.precioUnitario) {     // servidor antiguo: precio del inventario
              base.monto = String(redondear(base.precioUnitario));
              base.montoAuto = true;
            }
          }
        }
        return base;
      });

      if (nuevosItems.length === 0) {
        Toast.show({ type: 'info', text1: 'No entendí el audio', text2: 'Intenta de nuevo hablando claro' });
      } else {
        setItems(nuevosItems);
      }
    } catch (e: any) {
      if (e?.manejado) return; // [v2.1] voz agotada: ya se mostró el aviso con su opción
      const msg = e.response?.data?.detail || 'Error al interpretar audio';
      Toast.show({ type: 'error', text1: msg });
    } finally {
      setCargandoVoz(false);
    }
  };

  const actualizarItem = (index: number, campo: 'descripcion' | 'monto' | 'cantidadProducto', valorEscrito: string) => {
    const valor = campo === 'descripcion' ? valorEscrito : soloPositivo(valorEscrito);
    setItems(prev => prev.map((item, i) => {
      if (i !== index) return item;
      if (campo === 'monto') return { ...item, monto: valor, montoAuto: false };   // lo escribió el usuario
      if (campo === 'cantidadProducto' && item.montoAuto && item.precioUnitario) {
        const cant = parseFloat(valor.replace(',', '.'));
        return { ...item, cantidadProducto: valor, monto: cant > 0 ? String(redondear(item.precioUnitario * cant)) : item.monto };
      }
      return { ...item, [campo]: valor };
    }));
  };

  const vincularProducto = (index: number, producto: ProductoBase) => {
    setItems(prev => prev.map((item, i) => {
      if (i !== index) return item;
      const precio = Number(producto.precio_venta) || null;
      const cantidad = parseFloat(item.cantidadProducto) || 1;
      // Sin monto (o con monto puesto por el sistema): se usa el precio de venta del inventario
      const usarPrecio = precio != null && (!item.monto || parseFloat(item.monto) <= 0 || item.montoAuto);
      return {
        ...item,
        productoId: producto.id,
        productoNombre: producto.nombre,
        stockDisponible: producto.stock_actual,
        cantidadProducto: item.cantidadProducto || '1',
        precioUnitario: precio,
        ...(usarPrecio ? { monto: String(redondear(precio! * cantidad)), montoAuto: true } : {}),
      };
    }));
    setBuscandoIdx(null);
    setBusquedaProducto('');
  };

  // [v2.2] Elegir una sugerencia del autocompletado: vincula el producto y pone su precio de venta
  const elegirSugerencia = (index: number, producto: ProductoBase) => {
    setItems(prev => prev.map((item, i) => {
      if (i !== index) return item;
      const precio = Number(producto.precio_venta) || null;
      const cantidad = parseFloat(item.cantidadProducto) || 1;
      return {
        ...item,
        descripcion: producto.nombre,
        productoId: producto.id,
        productoNombre: producto.nombre,
        stockDisponible: producto.stock_actual,
        cantidadProducto: item.cantidadProducto || '1',
        precioUnitario: precio,
        ...(precio != null ? { monto: String(redondear(precio * cantidad)), montoAuto: true } : {}),
      };
    }));
    setSugerirIdx(null);
  };

  const desvincularProducto = (index: number) => {
    setItems(prev => prev.map((item, i) => i === index ? {
      ...item, productoId: null, productoNombre: null, stockDisponible: 0, precioUnitario: null, montoAuto: false,
    } : item));
  };

  const toggleItem = (index: number) => {
    setItems(prev => prev.map((item, i) => i === index ? { ...item, activo: !item.activo } : item));
  };

  const eliminarItem = (index: number) => {
    setItems(prev => prev.filter((_, i) => i !== index));
  };

  const agregarItem = () => {
    setItems(prev => [...prev, {
      descripcion: '', monto: '', confianza: 'alta', activo: true,
      productoId: null, productoNombre: null, stockDisponible: 0, cantidadProducto: '1',
      precioUnitario: null, montoAuto: false,
    }]);
  };

  const confirmarTodos = async () => {
    const activos = items.filter(i => i.activo);
    if (activos.length === 0) {
      Toast.show({ type: 'error', text1: 'Selecciona al menos un item' });
      return;
    }

    if (esCobroCliente && deudaCliente !== null) {
      const total = activos.reduce((sum, i) => sum + (parseFloat(i.monto) || 0), 0);
      const deuda = redondear(Math.max(deudaCliente, 0));
      if (deuda <= 0) {
        Toast.show({ type: 'error', text1: 'Este cliente no tiene deuda pendiente' });
        return;
      }
      if (redondear(total) > deuda) {
        Toast.show({ type: 'error', text1: `El pago (S/${total.toFixed(2)}) es mayor que la deuda`,
                     text2: `Puedes cobrar como máximo S/${deuda.toFixed(2)}`, visibilityTime: 4000 });
        return;
      }
    }

    const sinCantidad = activos.filter(i => i.productoId && !(parseFloat(i.cantidadProducto) > 0));
    if (sinCantidad.length > 0) {
      Toast.show({ type: 'error', text1: 'La cantidad debe ser mayor a cero',
                   text2: sinCantidad.map(i => i.productoNombre || i.descripcion).join(', ') });
      return;
    }

    const invalidos = activos.filter(i => !i.monto || parseFloat(i.monto) <= 0);
    if (invalidos.length > 0) {
      Toast.show({ type: 'error', text1: 'Todos los items deben tener un monto mayor a 0' });
      return;
    }

    // Aviso temprano (el backend igual lo bloquea con un 400): un pago a
    // proveedor no tiene sentido si no hay deuda pendiente. saldoActual
    // llega por route params desde proveedores/[id]/index.tsx.
    if (esProveedor && tipoParam === 'PAGO' && saldoActual !== undefined && parseFloat(saldoActual) <= 0) {
      Toast.show({ type: 'error', text1: 'Este proveedor no tiene deuda pendiente', text2: 'No se puede registrar un pago' });
      return;
    }

    // [v2.2] Cobro: cómo pagó (uno o varios métodos), como en ventas
    if (esCobroCliente) {
      const total = redondear(activos.reduce((sum, i) => sum + parseFloat(i.monto), 0));
      const err = errorPagos(pagosCobro, total, null);
      if (err) { Toast.show({ type: 'error', text1: err }); return; }
      const partes = pagosParaEnviar(pagosCobro, total);
      const etiqueta = (m: string) => METODOS_VENTA.find(x => x.value === m)?.label || m;
      Alert.alert(
        'Confirmar cobro',
        `Total: S/${total.toFixed(2)}\n\n${partes.map(p => `• ${etiqueta(p.metodo)}: S/${p.monto.toFixed(2)}`).join('\n')}`,
        [{ text: 'Cancelar', style: 'cancel' },
         { text: 'Confirmar', onPress: () => guardarCobro(partes, activos.map(i => i.descripcion).filter(Boolean).join(', ')) }],
      );
      return;
    }

    // [v2.2] Fiado a cliente: revisar precio, cantidades y stock antes de confirmar
    let lista = items.map((it, i) => ({ ...it, _i: i })).filter(i => i.activo);
    if (esFiadoCliente) {
      const ajustada = await revisarAntesDeGuardar(lista);
      if (!ajustada) return;
      lista = ajustada;
    }

    const totalSoles = lista.reduce((sum, i) => sum + parseFloat(i.monto), 0);

    Alert.alert(
      `Confirmar ${lista.length} ${tipoLabel.toLowerCase()}${lista.length > 1 ? 's' : ''}`,
      `Total: S/${totalSoles.toFixed(2)}\n\n${lista.map(i => `• ${i.descripcion || tipoLabel}: S/${parseFloat(i.monto).toFixed(2)}`).join('\n')}`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Confirmar todos',
          onPress: () => guardarTodos(lista),
        },
      ]
    );
  };

  /**
   * [v2.2] Revisiones del fiado. Devuelve la lista a guardar (con precios corregidos y
   * productos quitados si así lo eligió) o null si el usuario prefiere revisar.
   */
  const revisarAntesDeGuardar = async (inicial: (ItemEditable & { _i: number })[]) => {
    let lista = inicial;
    const revisar = () => revisarFiado(lista.map(it => ({
      indice: it._i,
      descripcion: it.descripcion,
      monto: parseFloat(it.monto) || 0,
      productoId: it.productoId,
      productoNombre: it.productoNombre,
      cantidad: parseFloat(String(it.cantidadProducto).replace(',', '.')) || 0,
      precioUnitario: it.precioUnitario,
      stockDisponible: it.stockDisponible,
      montoAuto: it.montoAuto,
    })), catalogoRef.current as ProductoCatalogo[]);

    // 1. Monto distinto al precio de inventario
    const precios = revisar().preciosDistintos;
    if (precios.length) {
      const r = await preguntar('Verifica el precio',
        `${precios.map(p => `• ${p.texto}`).join('\n')}\n\nVerifica nuevamente antes de guardar.`,
        ['Revisar', 'Usar precio del inventario', 'Mantener mi monto']);
      if (r === 0) return null;
      if (r === 1) {
        const sugeridos = new Map(precios.map(p => [p.indice, p.montoSugerido]));
        lista = lista.map(it => sugeridos.has(it._i)
          ? { ...it, monto: String(sugeridos.get(it._i)), montoAuto: true } : it);
        setItems(prev => prev.map((it, i) => sugeridos.has(i)
          ? { ...it, monto: String(sugeridos.get(i)), montoAuto: true } : it));
      }
    }

    // 2. Cantidades inusuales (por voz o por teclado)
    const raras = revisar().cantidadesRaras;
    if (raras.length) {
      const r = await preguntar('Cantidad inusual',
        `${raras.map(c => `• ${c.texto}`).join('\n')}\n\n¿Las cantidades son correctas?`,
        ['Revisar', 'Sí, son correctas']);
      if (r === 0) return null;
    }

    // 3. Productos que no están en stock
    const sinStock = revisar().sinStock;
    if (sinStock.length) {
      const r = await preguntar('No está en stock',
        `${sinStock.map(c => `• ${c.texto}`).join('\n')}\n\n¿Deseas continuar con ${sinStock.length === 1 ? 'este producto' : 'estos productos'}?`,
        ['Revisar', 'No, quitarlos', 'Sí, continuar']);
      if (r === 0) return null;
      if (r === 1) {
        const quitar = new Set(sinStock.map(c => c.indice));
        lista = lista.filter(it => !quitar.has(it._i));
        setItems(prev => prev.map((it, i) => quitar.has(i) ? { ...it, activo: false } : it));
        if (lista.length === 0) {
          Toast.show({ type: 'info', text1: 'No quedan productos para guardar' });
          return null;
        }
      }
    }
    return lista;
  };

  const guardarCobro = async (partes: { metodo: string; monto: number }[], descripcion: string) => {
    setGuardando(true);
    try {
      await clientesApi.registrarCobro(id, {
        pagos: partes, descripcion: descripcion || undefined, transcripcion_voz: transcripcion || undefined,
      });
      const total = partes.reduce((a, p) => a + p.monto, 0);
      Toast.show({ type: 'success', text1: `✅ Cobro registrado: S/${total.toFixed(2)}`,
                   text2: partes.length > 1 ? partes.map(p => p.metodo).join(' + ') : undefined });
      // QR con el monto de cada parte por Yape o Plin (como en ventas)
      const cola = (['YAPE', 'PLIN'] as const)
        .map(m => ({ tipo: m.toLowerCase() as 'yape' | 'plin', monto: redondear(partes.filter(p => p.metodo === m).reduce((a, p) => a + p.monto, 0)) }))
        .filter(q => q.monto > 0 && (q.tipo === 'yape' ? personalizacion.yape_qr_base64 : personalizacion.plin_qr_base64));
      if (cola.length) {
        setQrTipo(cola[0].tipo); setQrMonto(cola[0].monto); setQrCola(cola.slice(1));
        setSalirAlCerrarQr(true); setQrVisible(true);
      } else {
        router.back();
      }
    } catch (e: any) {
      if (!e?.manejado) Toast.show({ type: 'error', text1: e.response?.data?.detail || 'No se pudo registrar el cobro' });
    } finally {
      setGuardando(false);
    }
  };

  const cerrarQr = () => {
    if (qrCola.length) {
      const [sig, ...resto] = qrCola;
      setQrTipo(sig.tipo); setQrMonto(sig.monto); setQrCola(resto);
      return;
    }
    setQrVisible(false);
    setQrMonto(null);
    if (salirAlCerrarQr) router.back();
  };

  const guardarTodos = async (lista: ItemEditable[]) => {
    const activos = lista.filter(i => parseFloat(i.monto) > 0);
    setGuardando(true);
    let guardados = 0;
    let errores = 0;

    try {
      const api = esProveedor ? proveedoresApi : clientesApi;
      for (const item of activos) {
        try {
          const cantidad = item.productoId ? (parseFloat(item.cantidadProducto) || 1) : undefined;
          await api.registrarMovimiento(id, {
            // "api" se elige en runtime (cliente vs proveedor) según
            // esProveedor, así que TS no puede probar que tipoParam
            // coincide con el subconjunto que cada API acepta — la
            // navegación hacia esta pantalla ya garantiza la combinación
            // correcta (ver rutas clientes/*/movimiento vs proveedores/*/movimiento).
            tipo: tipoParam as any,
            monto: parseFloat(item.monto),
            descripcion: item.descripcion || undefined,
            transcripcion_voz: transcripcion || undefined,
            ...(item.productoId ? { producto_id: item.productoId, cantidad } : {}),
          });
          guardados++;
        } catch (e: any) {
          errores++;
          if (e.response?.status === 402 || e.response?.status === 429) {
            // Límite de suscripción — parar
            Toast.show({ type: 'error', text1: e.response?.data?.detail || 'Límite alcanzado' });
            break;
          }
        }
      }
    } finally {
      setGuardando(false);
    }

    if (guardados > 0) {
      Toast.show({
        type: errores > 0 ? 'info' : 'success',
        text1: errores > 0
          ? `${guardados} guardados, ${errores} con error`
          : `✅ ${guardados} ${guardados === 1 ? 'item guardado' : 'items guardados'}`,
      });
      router.back();
    }
  };

  const totalActivo = items
    .filter(i => i.activo && i.monto && parseFloat(i.monto) > 0)
    .reduce((sum, i) => sum + parseFloat(i.monto), 0);

  const hayItems = items.length > 0;
  // Solo tiene sentido mostrar el QR de cobro cuando un CLIENTE viene a pagar
  // (el negocio recibe plata). En pago a proveedor sería al revés, no aplica.
  const puedeCobrarQR = tipoParam === 'PAGO' && !esProveedor &&
    (!!personalizacion.yape_qr_base64 || !!personalizacion.plin_qr_base64);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      {/* Modal QR de cobro (Yape / Plin) */}
      <Modal visible={qrVisible} transparent animationType="fade" onRequestClose={cerrarQr}>
        <View style={styles.qrOverlay}>
          <View style={styles.qrCard}>
            <Text style={styles.qrTitle}>Cobrar por {qrTipo === 'yape' ? 'Yape' : 'Plin'}</Text>
            {qrMonto !== null && <Text style={styles.qrMontoCobro}>S/{qrMonto.toFixed(2)}</Text>}
            <Image
              source={{ uri: `data:image/png;base64,${qrTipo === 'yape' ? personalizacion.yape_qr_base64 : personalizacion.plin_qr_base64}` }}
              style={styles.qrImage}
              resizeMode="contain"
            />
            <Text style={styles.qrHint}>Muestra este QR al cliente para que escanee y pague</Text>
            <TouchableOpacity style={styles.qrCerrarBtn} onPress={cerrarQr}>
              <Text style={styles.qrCerrarText}>
                {qrCola.length ? `Siguiente: QR de ${qrCola[0].tipo === 'yape' ? 'Yape' : 'Plin'}` : salirAlCerrarQr ? 'Cobro registrado ✓ — Cerrar' : 'Cerrar'}
              </Text>
            </TouchableOpacity>
          </View>
        </View>
      </Modal>

      <ScrollView contentContainerStyle={styles.scroll} showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">

        {/* Header */}
        <View style={styles.header}>
          <TouchableOpacity onPress={() => router.back()}>
            <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
          </TouchableOpacity>
          <View style={[styles.tipoBadge, { backgroundColor: colorTipo + '20', borderColor: colorTipo }]}>
            <Text style={[styles.tipoLabel, { color: colorTipo }]}>{tipoLabel}</Text>
          </View>
          <Ayuda id={esProveedor ? 'proveedorMovimiento' : esCobroCliente ? 'cobro' : 'fiado'} />
          {hayItems && (
            <TouchableOpacity onPress={() => { setItems([]); setTranscripcion(''); }} style={styles.resetBtn}>
              <Ionicons name="refresh" size={moderateScale(18)} color={Colors.gray400} />
            </TouchableOpacity>
          )}
        </View>

        {/* Botón de cobro QR — solo pago recibido de cliente */}
        {esCobroCliente && deudaCliente !== null && (
          <View style={styles.deudaBox}>
            <Text style={styles.deudaTexto}>
              Deuda actual: <Text style={styles.deudaMonto}>S/{Math.max(deudaCliente, 0).toFixed(2)}</Text>
              {'  '}· el pago no puede ser mayor
            </Text>
            {deudaCliente > 0 && (
              <TouchableOpacity onPress={() => {
                setModoManual(true);
                setItems([{ descripcion: 'Pago', monto: Math.max(deudaCliente, 0).toFixed(2), confianza: 'alta', activo: true,
                  productoId: null, productoNombre: null, stockDisponible: 0, cantidadProducto: '1', precioUnitario: null, montoAuto: false }]);
              }}>
                <Text style={styles.deudaAccion}>Cobrar toda la deuda</Text>
              </TouchableOpacity>
            )}
          </View>
        )}

        {puedeCobrarQR && (
          <View style={styles.qrBtnRow}>
            {!!personalizacion.yape_qr_base64 && (
              <TouchableOpacity style={[styles.qrBtn, { borderColor: '#7C3AED' }]} onPress={() => { setQrTipo('yape'); setQrVisible(true); }}>
                <Ionicons name="qr-code-outline" size={moderateScale(16)} color="#7C3AED" />
                <Text style={[styles.qrBtnText, { color: '#7C3AED' }]}>Mostrar QR Yape</Text>
              </TouchableOpacity>
            )}
            {!!personalizacion.plin_qr_base64 && (
              <TouchableOpacity style={[styles.qrBtn, { borderColor: '#0EA5E9' }]} onPress={() => { setQrTipo('plin'); setQrVisible(true); }}>
                <Ionicons name="qr-code-outline" size={moderateScale(16)} color="#0EA5E9" />
                <Text style={[styles.qrBtnText, { color: '#0EA5E9' }]}>Mostrar QR Plin</Text>
              </TouchableOpacity>
            )}
          </View>
        )}

        {/* Botón de voz — siempre visible */}
        {!hayItems && !modoManual && (
          <View style={styles.vozSection}>
            <Text style={styles.instruccionTitle}>
              {tipoParam === 'FIADO' ? '¿Qué le vas a fiar?' :
               tipoParam === 'PAGO' ? '¿Cuánto pagó?' : '¿Qué compraste?'}
            </Text>
            <Text style={styles.instruccionHint}>
              {esFiadoCliente
                ? 'Mantén presionado y di: "1 kilo de arroz y 2 inca kola" (el precio sale del inventario)'
                : 'Mantén presionado y habla de corrido: "arroz 2 kilos 5 soles, azúcar 1 kilo 3 soles..."'}
            </Text>
            {cargandoVoz ? (
              <View style={styles.procesando}>
                <ActivityIndicator color={Colors.primary} size="large" />
                <Text style={styles.procesandoText}>Interpretando con IA...</Text>
              </View>
            ) : (
              <BotonVoz
                onAudioReady={procesarAudio}
                onError={(msg) => Toast.show({ type: 'error', text1: msg })}
              />
            )}
            <TouchableOpacity onPress={() => setModoManual(true)} style={styles.manualLink}>
              <Ionicons name="create-outline" size={moderateScale(14)} color={Colors.primary} />
              <Text style={styles.manualLinkText}>Ingresar manualmente</Text>
            </TouchableOpacity>
          </View>
        )}

        {/* Modo manual inicial */}
        {modoManual && !hayItems && (
          <Card style={styles.manualCard}>
            <Text style={styles.sectionTitle}>Ingreso manual</Text>
            <TouchableOpacity onPress={agregarItem} style={styles.addBtn}>
              <Ionicons name="add-circle" size={moderateScale(20)} color={Colors.primary} />
              <Text style={styles.addBtnText}>Agregar item</Text>
            </TouchableOpacity>
          </Card>
        )}

        {/* Lista de items interpretados */}
        {hayItems && (
          <>
            {/* Transcripción */}
            {transcripcion ? (
              <View style={styles.transcripcionBox}>
                <Ionicons name="mic" size={moderateScale(13)} color={Colors.gray400} />
                <Text style={styles.transcripcionText}>"{transcripcion}"</Text>
              </View>
            ) : null}

            {/* Items editables */}
            <Text style={styles.sectionTitle}>
              {items.length} {items.length === 1 ? 'item detectado' : 'items detectados'}
            </Text>

            {items.map((item, index) => (
              <View key={index} style={[styles.itemCard, !item.activo && styles.itemInactivo]}>
                {/* Checkbox + eliminar */}
                <View style={styles.itemHeader}>
                  <TouchableOpacity onPress={() => toggleItem(index)} style={styles.checkbox}>
                    <Ionicons
                      name={item.activo ? 'checkbox' : 'square-outline'}
                      size={moderateScale(22)}
                      color={item.activo ? Colors.primary : Colors.gray400}
                    />
                  </TouchableOpacity>
                  {item.confianza === 'baja' && (
                    <View style={styles.alertaBaja}>
                      <Ionicons name="warning-outline" size={moderateScale(12)} color={Colors.warning} />
                      <Text style={styles.alertaBajaText}>Verificar</Text>
                    </View>
                  )}
                  <TouchableOpacity onPress={() => eliminarItem(index)} style={styles.deleteBtn}>
                    <Ionicons name="close-circle" size={moderateScale(18)} color={Colors.gray300} />
                  </TouchableOpacity>
                </View>

                {/* Campos editables */}
                <View style={styles.itemFields}>
                  <TextInput
                    style={[styles.inputDesc, !item.activo && styles.inputInactivo]}
                    value={item.descripcion}
                    onChangeText={v => actualizarItem(index, 'descripcion', v)}
                    placeholder={esFiadoCliente ? 'Escribe el producto (te sugerimos del inventario)' : 'Descripción del producto'}
                    placeholderTextColor={Colors.gray400}
                    editable={item.activo}
                    onFocus={() => esFiadoCliente && setSugerirIdx(index)}
                    onBlur={() => setTimeout(() => setSugerirIdx(cur => (cur === index ? null : cur)), 200)}
                  />
                  {/* [v2.2] Autocompletado desde el inventario (fiado a cliente, ítem sin producto) */}
                  {esFiadoCliente && sugerirIdx === index && !item.productoId && (() => {
                    const sugerencias = sugerirProductos(item.descripcion, indiceCatalogo);
                    if (item.descripcion.trim().length >= 2 && catalogo.length === 0) {
                      return <Text style={styles.vinculoResultSub}>Cargando tu inventario…</Text>;
                    }
                    return sugerencias.length > 0 ? (
                      <View style={styles.vinculoResultados}>
                        {sugerencias.map(p => (
                          <TouchableOpacity key={p.id} style={styles.vinculoResultItem} onPress={() => elegirSugerencia(index, p)}>
                            <Text style={styles.vinculoResultText}>{p.nombre}</Text>
                            <Text style={styles.vinculoResultSub}>
                              S/{Number(p.precio_venta).toFixed(2)} · {p.stock_actual > 0 ? `Stock: ${p.stock_actual}` : 'Sin stock'}
                            </Text>
                          </TouchableOpacity>
                        ))}
                      </View>
                    ) : null;
                  })()}
                  <View style={styles.montoRow}>
                    <Text style={styles.montoPrefix}>S/</Text>
                    <TextInput
                      style={[styles.inputMonto, !item.activo && styles.inputInactivo,
                        item.confianza === 'baja' && styles.inputMontoAlerta]}
                      value={item.monto}
                      onChangeText={v => actualizarItem(index, 'monto', v)}
                      placeholder="0.00"
                      placeholderTextColor={Colors.gray400}
                      keyboardType="decimal-pad"
                      editable={item.activo}
                    />
                  </View>

                  {/* Vínculo a producto de inventario (solo fiados a cliente) */}
                  {esFiadoCliente && item.activo && (
                    <View style={styles.vinculoBox}>
                      {item.productoId ? (
                        <View style={styles.vinculoChip}>
                          <Ionicons name="cube" size={moderateScale(14)} color={Colors.primary} />
                          <Text style={styles.vinculoChipText} numberOfLines={1}>
                            {item.productoNombre}{item.precioUnitario != null ? ` · S/${item.precioUnitario.toFixed(2)} c/u` : ''} · stock: {item.stockDisponible}
                          </Text>
                          <TextInput
                            style={styles.vinculoCantidad}
                            value={item.cantidadProducto}
                            onChangeText={v => actualizarItem(index, 'cantidadProducto', v)}
                            keyboardType="decimal-pad"
                            placeholder="1"
                          />
                          <TouchableOpacity onPress={() => desvincularProducto(index)}>
                            <Ionicons name="close-circle" size={moderateScale(16)} color={Colors.gray400} />
                          </TouchableOpacity>
                        </View>
                      ) : buscandoIdx === index ? (
                        <View>
                          <TextInput
                            style={styles.vinculoBuscar}
                            value={busquedaProducto}
                            onChangeText={setBusquedaProducto}
                            placeholder="Buscar producto en inventario..."
                            placeholderTextColor={Colors.gray400}
                            autoFocus
                          />
                          {busquedaProducto.trim().length > 0 && (
                            <View style={styles.vinculoResultados}>
                              {catalogo
                                .filter(p => p.nombre.toLowerCase().includes(busquedaProducto.trim().toLowerCase()))
                                .slice(0, 5)
                                .map(p => (
                                  <TouchableOpacity key={p.id} style={styles.vinculoResultItem} onPress={() => vincularProducto(index, p)}>
                                    <Text style={styles.vinculoResultText}>{p.nombre}</Text>
                                    <Text style={styles.vinculoResultSub}>Stock: {p.stock_actual}</Text>
                                  </TouchableOpacity>
                                ))}
                            </View>
                          )}
                          <TouchableOpacity onPress={() => { setBuscandoIdx(null); setBusquedaProducto(''); }}>
                            <Text style={styles.vinculoCancelar}>Cancelar</Text>
                          </TouchableOpacity>
                        </View>
                      ) : (
                        <TouchableOpacity onPress={() => { setBuscandoIdx(index); setBusquedaProducto(''); }} style={styles.vinculoLink}>
                          <Ionicons name="link-outline" size={moderateScale(13)} color={Colors.primary} />
                          <Text style={styles.vinculoLinkText}>Vincular a un producto del inventario (opcional)</Text>
                        </TouchableOpacity>
                      )}
                    </View>
                  )}
                </View>
              </View>
            ))}

            {/* Botones de acción sobre la lista */}
            <View style={styles.listaAcciones}>
              <TouchableOpacity onPress={agregarItem} style={styles.addItemBtn}>
                <Ionicons name="add" size={moderateScale(18)} color={Colors.primary} />
                <Text style={styles.addItemText}>Agregar otro</Text>
              </TouchableOpacity>
              <TouchableOpacity onPress={() => { setItems([]); setTranscripcion(''); }} style={styles.regrabarBtn}>
                <Ionicons name="mic" size={moderateScale(18)} color={Colors.textSecondary} />
                <Text style={styles.regrabarText}>Volver a grabar</Text>
              </TouchableOpacity>
            </View>

            {/* Total y botón confirmar */}
            <View style={styles.totalSection}>
              <View style={styles.totalRow}>
                <Text style={styles.totalLabel}>
                  Total ({items.filter(i => i.activo).length} items)
                </Text>
                <Text style={[styles.totalMonto, { color: colorTipo }]}>
                  S/{totalActivo.toFixed(2)}
                </Text>
              </View>
              {esCobroCliente && totalActivo > 0 && (
                <View style={styles.pagosCobro}>
                  <Text style={styles.pagosCobroTitulo}>¿Cómo pagó?</Text>
                  <EditorPagos total={redondear(totalActivo)} valor={pagosCobro} onCambiar={setPagosCobro} sinFiado />
                </View>
              )}
              <Button
                title={guardando ? 'Guardando...' : `Confirmar ${items.filter(i => i.activo).length > 1 ? 'todos' : ''}`}
                onPress={confirmarTodos}
                loading={guardando}
                disabled={items.filter(i => i.activo).length === 0}
              />
            </View>
          </>
        )}

        {/* Items agregados manualmente (modo manual activo) */}
        {modoManual && hayItems && (
          <TouchableOpacity onPress={agregarItem} style={styles.addItemBtn}>
            <Ionicons name="add" size={moderateScale(18)} color={Colors.primary} />
            <Text style={styles.addItemText}>Agregar otro item</Text>
          </TouchableOpacity>
        )}

      </ScrollView>

      {/* Micrófono flotante para regravar cuando ya hay items */}
      {hayItems && !guardando && (
        <View style={styles.fabContainer}>
          {cargandoVoz ? (
            <ActivityIndicator color={Colors.white} />
          ) : (
            <BotonVoz
              onAudioReady={procesarAudio}
              onError={(msg) => Toast.show({ type: 'error', text1: msg })}
            />
          )}
        </View>
      )}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  pagosCobro: { marginVertical: Spacing.sm, gap: Spacing.xs },
  pagosCobroTitulo: { fontSize: Typography.sm, fontWeight: Typography.bold, color: Colors.textPrimary },
  qrMontoCobro: { fontSize: Typography['2xl'], fontWeight: Typography.extrabold, color: Colors.textPrimary, textAlign: 'center' },
  deudaBox: { marginBottom: Spacing.md, padding: Spacing.md, borderRadius: Radius.md, backgroundColor: Colors.white,
              borderWidth: 1, borderColor: Colors.secondary, gap: Spacing.xs },
  deudaTexto: { fontSize: Typography.sm, color: Colors.textSecondary },
  deudaMonto: { fontWeight: Typography.bold, color: Colors.textPrimary },
  deudaAccion: { fontSize: Typography.sm, fontWeight: Typography.bold, color: Colors.secondary },
  safe: { flex: 1, backgroundColor: Colors.background },
  scroll: { flexGrow: 1, padding: Spacing.base, paddingBottom: moderateScale(120) },
  header: { flexDirection: 'row', alignItems: 'center', gap: Spacing.md, marginBottom: Spacing.xl },
  tipoBadge: { paddingHorizontal: Spacing.md, paddingVertical: Spacing.xs, borderRadius: Radius.full, borderWidth: 1.5 },
  tipoLabel: { fontSize: Typography.sm, fontWeight: Typography.bold },
  resetBtn: { marginLeft: 'auto', padding: Spacing.xs },
  // QR de cobro
  qrBtnRow: { flexDirection: 'row', gap: Spacing.sm, marginBottom: Spacing.lg },
  qrBtn: {
    flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.xs,
    borderWidth: 1.5, borderRadius: Radius.lg, paddingVertical: Spacing.sm, backgroundColor: Colors.white,
  },
  qrBtnText: { fontSize: Typography.sm, fontWeight: Typography.semibold },
  qrOverlay: {
    flex: 1, backgroundColor: 'rgba(0,0,0,0.7)',
    alignItems: 'center', justifyContent: 'center', padding: Spacing.xl,
  },
  qrCard: {
    backgroundColor: Colors.white, borderRadius: Radius.xl,
    padding: Spacing.xl, alignItems: 'center', gap: Spacing.md,
    width: '100%', maxWidth: moderateScale(340),
  },
  qrTitle: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary },
  qrImage: { width: moderateScale(220), height: moderateScale(220) },
  qrHint: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center' },
  qrCerrarBtn: {
    backgroundColor: Colors.secondary, borderRadius: Radius.xl,
    paddingHorizontal: Spacing.xl, paddingVertical: Spacing.md, marginTop: Spacing.sm,
  },
  qrCerrarText: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.white },
  vozSection: { alignItems: 'center', paddingTop: Spacing['2xl'], gap: Spacing.lg },
  instruccionTitle: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary, textAlign: 'center' },
  instruccionHint: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center', paddingHorizontal: Spacing.xl },
  procesando: { alignItems: 'center', gap: Spacing.md, paddingVertical: Spacing.xl },
  procesandoText: { fontSize: Typography.sm, color: Colors.textSecondary },
  manualLink: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, marginTop: Spacing.sm },
  manualLinkText: { fontSize: Typography.sm, color: Colors.primary, fontWeight: Typography.medium },
  manualCard: { marginTop: Spacing.base },
  transcripcionBox: {
    flexDirection: 'row', gap: Spacing.xs, alignItems: 'flex-start',
    backgroundColor: Colors.gray100, borderRadius: Radius.md,
    padding: Spacing.sm, marginBottom: Spacing.base,
  },
  transcripcionText: { fontSize: Typography.xs, color: Colors.textSecondary, flex: 1, fontStyle: 'italic' },
  sectionTitle: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.textPrimary, marginBottom: Spacing.sm },
  itemCard: {
    backgroundColor: Colors.white, borderRadius: Radius.lg,
    borderWidth: 1, borderColor: Colors.border,
    padding: Spacing.md, marginBottom: Spacing.sm,
  },
  itemInactivo: { opacity: 0.45 },
  itemHeader: { flexDirection: 'row', alignItems: 'center', marginBottom: Spacing.sm, gap: Spacing.xs },
  checkbox: { marginRight: Spacing.xs },
  alertaBaja: { flexDirection: 'row', alignItems: 'center', gap: 2, backgroundColor: Colors.warningLight, paddingHorizontal: Spacing.xs, paddingVertical: 2, borderRadius: Radius.sm },
  alertaBajaText: { fontSize: Typography.xs, color: Colors.warning, fontWeight: Typography.semibold },
  deleteBtn: { marginLeft: 'auto' },
  itemFields: { gap: Spacing.sm },
  inputDesc: {
    fontSize: Typography.base, color: Colors.textPrimary,
    borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.md,
    paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm,
  },
  inputInactivo: { color: Colors.gray400 },
  montoRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs },
  montoPrefix: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textSecondary },
  inputMonto: {
    flex: 1, fontSize: Typography['2xl'], fontWeight: Typography.extrabold, color: Colors.textPrimary,
    borderBottomWidth: 2, borderColor: Colors.primary,
    paddingVertical: Spacing.xs, textAlign: 'center',
  },
  inputMontoAlerta: { borderColor: Colors.warning },
  // Vínculo a producto de inventario
  vinculoBox: { marginTop: Spacing.xs },
  vinculoLink: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingVertical: Spacing.xs },
  vinculoLinkText: { fontSize: Typography.xs, color: Colors.primary, fontWeight: Typography.medium },
  vinculoChip: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.xs,
    backgroundColor: Colors.primaryLight, borderRadius: Radius.md,
    paddingHorizontal: Spacing.sm, paddingVertical: Spacing.xs,
  },
  vinculoChipText: { flex: 1, fontSize: Typography.xs, color: Colors.primary, fontWeight: Typography.medium },
  vinculoCantidad: {
    width: moderateScale(44), textAlign: 'center', fontSize: Typography.xs,
    backgroundColor: Colors.white, borderRadius: Radius.sm, borderWidth: 1,
    borderColor: Colors.primary, paddingVertical: 2, color: Colors.textPrimary,
  },
  vinculoBuscar: {
    backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border,
    borderRadius: Radius.md, paddingHorizontal: Spacing.sm, paddingVertical: Spacing.xs,
    fontSize: Typography.sm, color: Colors.textPrimary,
  },
  vinculoResultados: {
    backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border,
    borderRadius: Radius.md, marginTop: 2, overflow: 'hidden',
  },
  vinculoResultItem: {
    flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center',
    paddingHorizontal: Spacing.sm, paddingVertical: Spacing.xs,
    borderBottomWidth: 1, borderBottomColor: Colors.gray100,
  },
  vinculoResultText: { fontSize: Typography.xs, color: Colors.textPrimary, flex: 1 },
  vinculoResultSub: { fontSize: Typography.xs, color: Colors.textSecondary },
  vinculoCancelar: { fontSize: Typography.xs, color: Colors.textSecondary, marginTop: 4 },
  listaAcciones: { flexDirection: 'row', gap: Spacing.sm, marginTop: Spacing.xs, marginBottom: Spacing.base },
  addItemBtn: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, padding: Spacing.sm },
  addItemText: { fontSize: Typography.sm, color: Colors.primary, fontWeight: Typography.medium },
  regrabarBtn: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, padding: Spacing.sm },
  regrabarText: { fontSize: Typography.sm, color: Colors.textSecondary },
  addBtn: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, paddingVertical: Spacing.md },
  addBtnText: { fontSize: Typography.base, color: Colors.primary, fontWeight: Typography.semibold },
  totalSection: { gap: Spacing.md, marginTop: Spacing.base },
  totalRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingHorizontal: Spacing.xs },
  totalLabel: { fontSize: Typography.base, color: Colors.textSecondary, fontWeight: Typography.medium },
  totalMonto: { fontSize: Typography['3xl'], fontWeight: Typography.extrabold },
  fabContainer: { position: 'absolute', bottom: Spacing['2xl'], alignSelf: 'center' },
});
