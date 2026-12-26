/**
 * Pantalla de creación / edición de producto.
 * Cubre: nombre, código, categoría, unidad venta, unidad compra, factor conversión,
 * precio venta, costo, stock inicial, stock mínimo, fecha vencimiento, IGV.
 */
import React, { useState, useEffect } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  TextInput, ActivityIndicator, Alert, Switch,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { inventarioApi } from '../../services/api';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { soloDecimal } from '../../utils/numeros';
import { SelectorFecha } from '../../components/common/SelectorFecha';
import { Ayuda } from '../../components/common/Ayuda';

const UNIDADES = [
  { value: 'UND', label: 'Unidad (und)' },
  { value: 'KG',  label: 'Kilogramo (kg)' },
  { value: 'G',   label: 'Gramo (g)' },
  { value: 'LT',  label: 'Litro (lt)' },
  { value: 'ML',  label: 'Mililitro (ml)' },
  { value: 'CJA', label: 'Caja (cja)' },
  { value: 'BOL', label: 'Bolsa (bol)' },
  { value: 'DOC', label: 'Docena (doc)' },
  { value: 'PAQ', label: 'Paquete (paq)' },
  { value: 'M',   label: 'Metro (m)' },
  { value: 'SRV', label: 'Servicio (srv)' },
];

interface Categoria { id: string; nombre: string; }

export default function ProductoFormScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const isEdit = !!id;

  const [loading, setLoading] = useState(isEdit);
  const [guardando, setGuardando] = useState(false);
  const [categorias, setCategorias] = useState<Categoria[]>([]);

  // Campos
  const [nombre, setNombre] = useState('');
  const [codigo, setCodigo] = useState('');
  const [categoriaId, setCategoriaId] = useState<string | null>(null);
  const [unidadVenta, setUnidadVenta] = useState('UND');
  const [unidadCompra, setUnidadCompra] = useState('UND');
  const [factor, setFactor] = useState('1');
  const [precioVenta, setPrecioVenta] = useState('');
  const [costo, setCosto] = useState('');
  const [stockInicial, setStockInicial] = useState('0');
  const [stockMinimo, setStockMinimo] = useState('0');
  const [fechaVenc, setFechaVenc] = useState('');
  const [tieneIGV, setTieneIGV] = useState(true);

  // Pickers visibles
  const [showUnidadVenta, setShowUnidadVenta] = useState(false);
  const [showUnidadCompra, setShowUnidadCompra] = useState(false);

  useEffect(() => {
    inventarioApi.listarCategorias().then(r => setCategorias(r.data)).catch(() => {});
    if (isEdit) {
      inventarioApi.obtenerProducto(id!).then(r => {
        const p = r.data;
        setNombre(p.nombre || '');
        setCodigo(p.codigo || '');
        setCategoriaId(p.categoria_id || null);
        setUnidadVenta(p.unidad_venta || 'UND');
        setUnidadCompra(p.unidad_compra || 'UND');
        setFactor(String(p.factor_conversion || 1));
        setPrecioVenta(String(p.precio_venta || ''));
        setCosto(String(p.costo_promedio || ''));
        setStockInicial(String(p.stock_actual || 0));
        setStockMinimo(String(p.stock_minimo || 0));
        setFechaVenc(p.fecha_vencimiento || '');
        setTieneIGV(p.afectacion_igv === '10');
      }).catch(() => {
        Toast.show({ type: 'error', text1: 'Error al cargar producto' });
      }).finally(() => setLoading(false));
    }
  }, []);

  const guardar = async () => {
    if (!nombre.trim()) {
      Toast.show({ type: 'error', text1: 'El nombre es obligatorio' });
      return;
    }
    const precio = parseFloat(precioVenta);
    if (isNaN(precio) || precio < 0) {
      Toast.show({ type: 'error', text1: 'Precio de venta inválido' });
      return;
    }
    const factorNum = parseFloat(factor);
    if (isNaN(factorNum) || factorNum <= 0) {
      Toast.show({ type: 'error', text1: 'Factor de conversión debe ser mayor a 0' });
      return;
    }

    setGuardando(true);
    try {
      const payload = {
        nombre: nombre.trim(),
        codigo: codigo.trim() || undefined,
        categoria_id: categoriaId || undefined,
        unidad_venta: unidadVenta,
        unidad_compra: unidadCompra,
        factor_conversion: factorNum,
        precio_venta: precio,
        costo_promedio: parseFloat(costo) || 0,
        stock_actual: parseFloat(stockInicial) || 0,
        stock_minimo: parseFloat(stockMinimo) || 0,
        fecha_vencimiento: fechaVenc || undefined,
        afectacion_igv: tieneIGV ? '10' : '30',
      };

      if (isEdit) {
        await inventarioApi.actualizarProducto(id!, payload);
        Toast.show({ type: 'success', text1: 'Producto actualizado' });
      } else {
        await inventarioApi.crearProducto(payload);
        Toast.show({ type: 'success', text1: 'Producto creado' });
      }
      router.back();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al guardar') });
    } finally {
      setGuardando(false);
    }
  };

  if (loading) return <ActivityIndicator style={{ flex: 1 }} color={Colors.secondary} size="large" />;

  const factorNum = parseFloat(factor) || 1;
  const mismaUnidad = unidadVenta === unidadCompra && factorNum === 1;

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()} style={styles.back}>
          <Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.headerTitle, { flexShrink: 1 }]} numberOfLines={2}>{isEdit ? 'Editar producto' : 'Nuevo producto'}</Text><Ayuda id="productoForm" /></View>
        <TouchableOpacity onPress={guardar} disabled={guardando}>
          <Text style={[styles.guardarBtn, guardando && { opacity: 0.4 }]}>
            {guardando ? 'Guardando...' : 'Guardar'}
          </Text>
        </TouchableOpacity>
      </View>

      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">

        {/* Nombre y código */}
        <Text style={styles.section}>Información básica</Text>
        <Text style={styles.label}>Nombre *</Text>
        <TextInput style={styles.input} value={nombre} onChangeText={setNombre} placeholder="Ej: Aceite Primor 1L" placeholderTextColor={Colors.gray400} autoCapitalize="words" />
        <Text style={styles.label}>Código / SKU</Text>
        <TextInput style={styles.input} value={codigo} onChangeText={setCodigo} placeholder="Ej: 7751000234567 (opcional)" placeholderTextColor={Colors.gray400} />

        {/* Categoría */}
        {categorias.length > 0 && (
          <>
            <Text style={styles.label}>Categoría</Text>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.catScroll}>
              {[{ id: '', nombre: 'Sin categoría' }, ...categorias].map(cat => (
                <TouchableOpacity
                  key={cat.id}
                  style={[styles.catChip, categoriaId === (cat.id || null) && styles.catChipActive]}
                  onPress={() => setCategoriaId(cat.id || null)}
                >
                  <Text style={[styles.catChipText, categoriaId === (cat.id || null) && styles.catChipTextActive]}>
                    {cat.nombre}
                  </Text>
                </TouchableOpacity>
              ))}
            </ScrollView>
          </>
        )}

        {/* Unidades */}
        <Text style={styles.section}>Unidades de medida</Text>
        <Text style={styles.hint}>Define cómo vendes y cómo compras este producto. Si son iguales, deja el factor en 1.</Text>

        <Text style={styles.label}>Unidad de venta (cómo lo vendes)</Text>
        <TouchableOpacity style={styles.picker} onPress={() => setShowUnidadVenta(!showUnidadVenta)}>
          <Text style={styles.pickerText}>{UNIDADES.find(u => u.value === unidadVenta)?.label || unidadVenta}</Text>
          <Ionicons name={showUnidadVenta ? 'chevron-up' : 'chevron-down'} size={moderateScale(18)} color={Colors.gray400} />
        </TouchableOpacity>
        {showUnidadVenta && (
          <View style={styles.pickerOptions}>
            {UNIDADES.map(u => (
              <TouchableOpacity key={u.value} style={styles.pickerOption} onPress={() => { setUnidadVenta(u.value); setShowUnidadVenta(false); }}>
                <Text style={[styles.pickerOptionText, unidadVenta === u.value && styles.pickerOptionActive]}>{u.label}</Text>
              </TouchableOpacity>
            ))}
          </View>
        )}

        <Text style={styles.label}>Unidad de compra (cómo lo recibes del proveedor)</Text>
        <TouchableOpacity style={styles.picker} onPress={() => setShowUnidadCompra(!showUnidadCompra)}>
          <Text style={styles.pickerText}>{UNIDADES.find(u => u.value === unidadCompra)?.label || unidadCompra}</Text>
          <Ionicons name={showUnidadCompra ? 'chevron-up' : 'chevron-down'} size={moderateScale(18)} color={Colors.gray400} />
        </TouchableOpacity>
        {showUnidadCompra && (
          <View style={styles.pickerOptions}>
            {UNIDADES.map(u => (
              <TouchableOpacity key={u.value} style={styles.pickerOption} onPress={() => { setUnidadCompra(u.value); setShowUnidadCompra(false); }}>
                <Text style={[styles.pickerOptionText, unidadCompra === u.value && styles.pickerOptionActive]}>{u.label}</Text>
              </TouchableOpacity>
            ))}
          </View>
        )}

        {!mismaUnidad && (
          <>
            <Text style={styles.label}>Factor de conversión</Text>
            <TextInput
              style={styles.input}
              value={factor}
              onChangeText={(v) => setFactor(soloDecimal(v))}
              keyboardType="decimal-pad"
              placeholder="Ej: 12 (1 caja = 12 und)"
              placeholderTextColor={Colors.gray400}
            />
            {factorNum > 0 && (
              <View style={styles.conversionPreview}>
                <Ionicons name="information-circle-outline" size={moderateScale(14)} color={Colors.primary} />
                <Text style={styles.conversionText}>
                  1 {UNIDADES.find(u => u.value === unidadCompra)?.label.split(' ')[0]} = {factorNum} {UNIDADES.find(u => u.value === unidadVenta)?.label.split(' ')[0]}
                </Text>
              </View>
            )}
          </>
        )}

        {/* Precios */}
        <Text style={styles.section}>Precios</Text>
        <Text style={styles.label}>Precio de venta (S/)</Text>
        <TextInput style={styles.input} value={precioVenta} onChangeText={(v) => setPrecioVenta(soloDecimal(v))} keyboardType="decimal-pad" placeholder="0.00" placeholderTextColor={Colors.gray400} />
        <Text style={styles.label}>Costo promedio (S/) — opcional</Text>
        <TextInput style={styles.input} value={costo} onChangeText={(v) => setCosto(soloDecimal(v))} keyboardType="decimal-pad" placeholder="0.00" placeholderTextColor={Colors.gray400} />

        {/* Stock */}
        <Text style={styles.section}>Stock</Text>
        {!isEdit && (
          <>
            <Text style={styles.label}>Stock inicial</Text>
            <TextInput style={styles.input} value={stockInicial} onChangeText={(v) => setStockInicial(soloDecimal(v))} keyboardType="decimal-pad" placeholder="0" placeholderTextColor={Colors.gray400} />
          </>
        )}
        <Text style={styles.label}>Stock mínimo (alerta cuando baje de este nivel)</Text>
        <TextInput style={styles.input} value={stockMinimo} onChangeText={(v) => setStockMinimo(soloDecimal(v))} keyboardType="decimal-pad" placeholder="0" placeholderTextColor={Colors.gray400} />

        {/* Vencimiento */}
        <Text style={styles.section}>Vencimiento</Text>
        <SelectorFecha etiqueta="Fecha de vencimiento (opcional)" valor={fechaVenc} onCambiar={(iso) => setFechaVenc(iso || '')}
          opcional placeholder="Sin fecha de vencimiento" />

        {/* IGV */}
        <Text style={styles.section}>Impuestos</Text>
        <View style={styles.switchRow}>
          <View style={{ flex: 1 }}>
            <Text style={styles.label}>Producto gravado con IGV (18%)</Text>
            <Text style={styles.hint}>Para SUNAT / facturación electrónica futura</Text>
          </View>
          <Switch value={tieneIGV} onValueChange={setTieneIGV} trackColor={{ true: Colors.secondary }} />
        </View>

        <View style={{ height: Spacing['4xl'] }} />
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: Spacing.base, borderBottomWidth: 1, borderBottomColor: Colors.border },
  back: { padding: Spacing.xs },
  headerTitle: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  guardarBtn: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.secondary },
  body: { padding: Spacing.base, gap: Spacing.xs },
  section: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.textPrimary, marginTop: Spacing.xl, marginBottom: Spacing.sm, paddingBottom: Spacing.xs, borderBottomWidth: 1, borderBottomColor: Colors.border },
  label: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textSecondary, marginTop: Spacing.md, marginBottom: Spacing.xs },
  hint: { fontSize: Typography.xs, color: Colors.gray400, marginBottom: Spacing.sm },
  input: { backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.lg, paddingHorizontal: Spacing.md, paddingVertical: Spacing.md, fontSize: Typography.base, color: Colors.textPrimary },
  picker: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.lg, paddingHorizontal: Spacing.md, paddingVertical: Spacing.md },
  pickerText: { fontSize: Typography.base, color: Colors.textPrimary },
  pickerOptions: { backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.lg, overflow: 'hidden', marginTop: 2 },
  pickerOption: { paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm, borderBottomWidth: 1, borderBottomColor: Colors.border },
  pickerOptionText: { fontSize: Typography.sm, color: Colors.textPrimary },
  pickerOptionActive: { color: Colors.secondary, fontWeight: Typography.bold },
  conversionPreview: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, backgroundColor: Colors.primaryLight, borderRadius: Radius.md, padding: Spacing.sm, marginTop: Spacing.xs },
  conversionText: { fontSize: Typography.sm, color: Colors.primary, fontWeight: Typography.medium },
  catScroll: { marginBottom: Spacing.sm },
  catChip: { paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm, backgroundColor: Colors.white, borderRadius: Radius.full, borderWidth: 1, borderColor: Colors.border, marginRight: Spacing.sm },
  catChipActive: { backgroundColor: Colors.secondary, borderColor: Colors.secondary },
  catChipText: { fontSize: Typography.sm, color: Colors.textSecondary },
  catChipTextActive: { color: Colors.white, fontWeight: Typography.semibold },
  switchRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.md, backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, borderWidth: 1, borderColor: Colors.border },
});
