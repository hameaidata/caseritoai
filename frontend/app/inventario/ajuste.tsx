import React, { useState } from 'react';
import {
  View, Text, StyleSheet, TouchableOpacity,
  TextInput, Alert, ScrollView, ActivityIndicator,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { inventarioApi } from '../../src/services/api';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../src/theme';
import { soloDecimal } from '../../src/utils/numeros';
import { Ayuda } from '../../src/components/common/Ayuda';

export default function AjusteStockScreen() {
  const router = useRouter();
  const { id, nombre, stock } = useLocalSearchParams<{ id: string; nombre: string; stock: string }>();
  const [cantidad, setCantidad] = useState('');
  const [descripcion, setDescripcion] = useState('');
  const [tipo, setTipo] = useState<'entrada' | 'salida'>('entrada');
  const [loading, setLoading] = useState(false);

  const stockActual = parseFloat(stock || '0');
  const cantidadNum = parseFloat(cantidad) || 0;
  const nuevoStock = tipo === 'entrada' ? stockActual + cantidadNum : stockActual - cantidadNum;

  const confirmar = async () => {
    if (!cantidadNum || cantidadNum <= 0) {
      Alert.alert('Error', 'Ingresa una cantidad válida mayor a 0');
      return;
    }
    if (tipo === 'salida' && cantidadNum > stockActual) {
      Alert.alert('Error', `No puedes retirar más de ${stockActual} unidades en stock`);
      return;
    }
    setLoading(true);
    try {
      const cantidadAjuste = tipo === 'salida' ? -cantidadNum : cantidadNum;
      await inventarioApi.ajustarStock(id!, {
        cantidad: cantidadAjuste,
        descripcion: descripcion || undefined,
      });
      Alert.alert('Ajuste aplicado', `Stock actualizado a ${nuevoStock.toFixed(2)}`, [
        { text: 'OK', onPress: () => router.back() },
      ]);
    } catch (e: any) {
      Alert.alert('Error', e.response?.data?.detail || 'No se pudo aplicar el ajuste');
    } finally {
      setLoading(false);
    }
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      {/* Header */}
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()} style={styles.backBtn}>
          <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <View style={{ flex: 1 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.title, { flexShrink: 1 }]} numberOfLines={2}>Ajustar stock</Text><Ayuda id="ajuste" /></View>
          <Text style={styles.subtitle} numberOfLines={1}>{nombre}</Text>
        </View>
      </View>

      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        {/* Stock actual */}
        <View style={styles.stockBox}>
          <Text style={styles.stockLabel}>Stock actual</Text>
          <Text style={styles.stockValue}>{stockActual.toFixed(2)}</Text>
        </View>

        {/* Tipo ajuste */}
        <Text style={styles.label}>Tipo de ajuste</Text>
        <View style={styles.tipoRow}>
          <TouchableOpacity
            style={[styles.tipoBtn, tipo === 'entrada' && { backgroundColor: Colors.secondary, borderColor: Colors.secondary }]}
            onPress={() => setTipo('entrada')}
          >
            <Ionicons name="add-circle" size={moderateScale(18)} color={tipo === 'entrada' ? Colors.white : Colors.secondary} />
            <Text style={[styles.tipoBtnText, tipo === 'entrada' && { color: Colors.white }]}>Entrada</Text>
          </TouchableOpacity>
          <TouchableOpacity
            style={[styles.tipoBtn, tipo === 'salida' && { backgroundColor: Colors.danger, borderColor: Colors.danger }]}
            onPress={() => setTipo('salida')}
          >
            <Ionicons name="remove-circle" size={moderateScale(18)} color={tipo === 'salida' ? Colors.white : Colors.danger} />
            <Text style={[styles.tipoBtnText, tipo === 'salida' && { color: Colors.white }]}>Salida</Text>
          </TouchableOpacity>
        </View>

        {/* Cantidad */}
        <Text style={styles.label}>Cantidad</Text>
        <TextInput
          style={styles.input}
          value={cantidad}
          onChangeText={(v) => setCantidad(soloDecimal(v))}
          keyboardType="decimal-pad"
          placeholder="Ej: 10"
          placeholderTextColor={Colors.gray400}
        />

        {/* Preview nuevo stock */}
        {cantidadNum > 0 && (
          <View style={[styles.previewBox, { borderColor: tipo === 'entrada' ? Colors.secondary : Colors.danger }]}>
            <Text style={styles.previewLabel}>Nuevo stock:</Text>
            <Text style={[styles.previewValue, { color: tipo === 'entrada' ? Colors.secondary : Colors.danger }]}>
              {nuevoStock.toFixed(2)}
            </Text>
          </View>
        )}

        {/* Descripción */}
        <Text style={styles.label}>Motivo (opcional)</Text>
        <TextInput
          style={[styles.input, { height: moderateScale(80), textAlignVertical: 'top' }]}
          value={descripcion}
          onChangeText={setDescripcion}
          placeholder="Ej: Conteo físico, merma, donación..."
          placeholderTextColor={Colors.gray400}
          multiline
        />

        {/* Botón confirmar */}
        <TouchableOpacity
          style={[styles.confirmarBtn, { backgroundColor: tipo === 'entrada' ? Colors.secondary : Colors.danger }]}
          onPress={confirmar}
          disabled={loading}
        >
          {loading
            ? <ActivityIndicator color={Colors.white} />
            : <Text style={styles.confirmarText}>Aplicar ajuste</Text>
          }
        </TouchableOpacity>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.sm,
    padding: Spacing.base, borderBottomWidth: 1, borderBottomColor: Colors.border,
    backgroundColor: Colors.white,
  },
  backBtn: { padding: Spacing.xs },
  title: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  subtitle: { fontSize: Typography.xs, color: Colors.textSecondary },
  content: { padding: Spacing.base, gap: Spacing.base },
  stockBox: {
    backgroundColor: Colors.white, borderRadius: Radius.xl,
    padding: Spacing.lg, alignItems: 'center',
    borderWidth: 2, borderColor: Colors.border,
  },
  stockLabel: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: Spacing.xs },
  stockValue: { fontSize: Typography['3xl'], fontWeight: Typography.extrabold, color: Colors.textPrimary },
  label: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textPrimary },
  tipoRow: { flexDirection: 'row', gap: Spacing.sm },
  tipoBtn: {
    flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center',
    gap: Spacing.xs, padding: Spacing.sm, borderRadius: Radius.lg,
    borderWidth: 2, borderColor: Colors.border, backgroundColor: Colors.white,
  },
  tipoBtnText: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.textPrimary },
  input: {
    backgroundColor: Colors.white, borderRadius: Radius.lg, borderWidth: 1,
    borderColor: Colors.border, padding: Spacing.sm, fontSize: Typography.base,
    color: Colors.textPrimary,
  },
  previewBox: {
    flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center',
    padding: Spacing.sm, borderRadius: Radius.lg, borderWidth: 2,
    backgroundColor: Colors.white,
  },
  previewLabel: { fontSize: Typography.base, color: Colors.textSecondary, fontWeight: Typography.medium },
  previewValue: { fontSize: Typography.xl, fontWeight: Typography.bold },
  confirmarBtn: {
    borderRadius: Radius.xl, padding: Spacing.base,
    alignItems: 'center', marginTop: Spacing.sm,
  },
  confirmarText: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.white },
});
