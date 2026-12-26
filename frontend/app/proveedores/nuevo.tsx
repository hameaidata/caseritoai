import React, { useState } from 'react';
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, KeyboardAvoidingView, Platform } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { useForm, Controller } from 'react-hook-form';
import { z } from 'zod';
import { zodResolver } from '@hookform/resolvers/zod';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { proveedoresApi } from '../../src/services/api';
import { Input } from '../../src/components/common/Input';
import { Button } from '../../src/components/common/Button';
import { ContactPickerModal } from '../../src/components/common/ContactPickerModal';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../src/theme';
import { mensajeErrorApi } from '../../src/utils/mensajeErrorApi';
import { useAuthStore } from '../../src/store/authStore';
import { useCatalogos } from '../../src/components/compras/useCatalogos';
import { soloEntero } from '../../src/utils/numeros';
import { Ayuda } from '../../src/components/common/Ayuda';

const schema = z.object({
  nombre: z.string().min(2, 'Nombre requerido'),
  celular: z.string().optional(),
  ruc: z.string().optional(),
  dias_credito: z.string().optional(),
});
type FormData = z.infer<typeof schema>;

export default function NuevoProveedorScreen() {
  const router = useRouter();
  const [guardando, setGuardando] = useState(false);
  const [pickerVisible, setPickerVisible] = useState(false);
  const { usuario } = useAuthStore();
  const etiquetaId = useCatalogos(usuario?.negocio_id)?.etiqueta_id ?? 'RUC';

  const { control, handleSubmit, setValue, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
  });

  const onSubmit = async (data: FormData) => {
    setGuardando(true);
    try {
      await proveedoresApi.crear({ ...data, ruc: data.ruc?.trim() || undefined, dias_credito: Number(data.dias_credito) || 0 });
      Toast.show({ type: 'success', text1: 'Proveedor registrado' });
      router.back();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al guardar') });
    } finally {
      setGuardando(false);
    }
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.flex}>
        <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
          <View style={styles.header}>
            <TouchableOpacity onPress={() => router.back()}>
              <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
            </TouchableOpacity>
            <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.title, { flexShrink: 1 }]} numberOfLines={2}>Nuevo proveedor</Text><Ayuda id="nuevoProveedor" /></View>
            <View style={{ width: moderateScale(22) }} />
          </View>

          <ContactPickerModal
            visible={pickerVisible}
            onClose={() => setPickerVisible(false)}
            onSelect={(c) => {
              setValue('nombre', c.nombre);
              setValue('celular', c.celular);
            }}
          />

          {/* Importar de contactos */}
          <TouchableOpacity style={styles.importBtn} onPress={() => setPickerVisible(true)}>
            <Ionicons name="person-add-outline" size={moderateScale(20)} color={Colors.warning} />
            <Text style={styles.importText}>Importar desde contactos</Text>
          </TouchableOpacity>

          <View style={styles.divider}>
            <View style={styles.dividerLine} />
            <Text style={styles.dividerText}>o ingresa manualmente</Text>
            <View style={styles.dividerLine} />
          </View>

          <Controller control={control} name="nombre" render={({ field: { onChange, value } }) => (
            <Input label="Nombre del proveedor" placeholder="Distribuidora Gloria" leftIcon="storefront-outline" onChangeText={onChange} value={value} error={errors.nombre?.message} autoCapitalize="words" />
          )} />
          <Controller control={control} name="celular" render={({ field: { onChange, value } }) => (
            <Input label="Celular (opcional)" placeholder="999888777" leftIcon="phone-portrait-outline" keyboardType="phone-pad" onChangeText={onChange} value={value || ''} />
          )} />
          <Controller control={control} name="ruc" render={({ field: { onChange, value } }) => (
            <Input label={`${etiquetaId} (opcional)`} placeholder={etiquetaId} leftIcon="card-outline" autoCapitalize="characters" onChangeText={onChange} value={value || ''} />
          )} />
          <Controller control={control} name="dias_credito" render={({ field: { onChange, value } }) => (
            <Input label="Días de crédito habituales (opcional)" placeholder="0 = paga al contado" leftIcon="calendar-outline" keyboardType="number-pad" onChangeText={(v: string) => onChange(soloEntero(v))} value={value || ''} />
          )} />

          <Button title="Guardar proveedor" onPress={handleSubmit(onSubmit)} loading={guardando} fullWidth size="lg" />
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  flex: { flex: 1 },
  scroll: { padding: Spacing.base },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: Spacing.xl },
  title: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary },
  importBtn: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, justifyContent: 'center', borderWidth: 1.5, borderColor: Colors.warning, borderRadius: Radius.lg, padding: Spacing.md, marginBottom: Spacing.base },
  importText: { fontSize: Typography.base, color: Colors.warning, fontWeight: Typography.semibold },
  divider: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginBottom: Spacing.base },
  dividerLine: { flex: 1, height: 1, backgroundColor: Colors.border },
  dividerText: { fontSize: Typography.xs, color: Colors.textSecondary },
});
