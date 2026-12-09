import React, { useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView, KeyboardAvoidingView,
  Platform, TouchableOpacity,
} from 'react-native';
import { useForm, Controller } from 'react-hook-form';
import { z } from 'zod';
import { zodResolver } from '@hookform/resolvers/zod';
import { useRouter } from 'expo-router';
import Toast from 'react-native-toast-message';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';

import { Input } from '../../components/common/Input';
import { Button } from '../../components/common/Button';
import { useAuthStore } from '../../store/authStore';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { PAISES, PAIS_POR_DEFECTO, errorRuc, etiquetaId, limpiarRuc, tipoRuc } from '../../utils/ruc';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';

const schema = z.object({
  nombre_negocio: z.string().min(2, 'Nombre del negocio requerido'),
  // [v2.1] País (Perú por defecto) y número fiscal obligatorio y único dentro del país
  pais: z.enum(['PE', 'CL', 'BO', 'CO']),
  ruc: z.string(),
  celular_negocio: z.string().min(8, 'Celular inválido'),
  nombre_usuario: z.string().min(2, 'Tu nombre es requerido'),
  email: z.string().email('Email inválido'),
  password: z.string().min(6, 'Mínimo 6 caracteres'),
  confirmar_password: z.string(),
}).superRefine((d, ctx) => {
  const e = errorRuc(d.ruc || '', d.pais);
  if (e) ctx.addIssue({ code: z.ZodIssueCode.custom, message: e, path: ['ruc'] });
}).refine(d => d.password === d.confirmar_password, {
  message: 'Las contraseñas no coinciden',
  path: ['confirmar_password'],
});

type FormData = z.infer<typeof schema>;

export default function RegisterScreen() {
  const router = useRouter();
  const { register: registerUser, loading } = useAuthStore();
  const [paso, setPaso] = useState<1 | 2>(1);

  const { control, handleSubmit, formState: { errors }, trigger, setError, watch, setValue } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: { pais: PAIS_POR_DEFECTO },
    mode: 'onBlur',
  });

  const pais = watch('pais') || PAIS_POR_DEFECTO;
  const etiqueta = etiquetaId(pais);

  const irPaso2 = async () => {
    const ok = await trigger(['nombre_negocio', 'celular_negocio']);
    const e = errorRuc(watch('ruc') || '', pais);
    if (e) setError('ruc', { type: 'validate', message: e });
    if (ok && !e) setPaso(2);
  };

  const onSubmit = async (data: FormData) => {
    try {
      await registerUser(
        { nombre: data.nombre_negocio, celular: data.celular_negocio, ruc: limpiarRuc(data.ruc), pais: data.pais },
        { nombre: data.nombre_usuario, email: data.email, password: data.password }
      );
      router.replace('/(tabs)');
    } catch (e: any) {
      const msg = mensajeErrorApi(e, 'Error al registrar');
      // [v2.1] Un problema con el RUC se muestra en su campo (paso 1)
      if (/\b(RUC|RUT|NIT)\b/.test(msg)) {
        setPaso(1);
        setError('ruc', { type: 'server', message: msg });
        return;
      }
      Toast.show({ type: 'error', text1: msg });
    }
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.flex}>
        <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>

          {/* Header */}
          <View style={styles.header}>
            <TouchableOpacity onPress={() => paso === 2 ? setPaso(1) : router.back()} style={styles.back}>
              <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.primary} />
            </TouchableOpacity>
            <Text style={styles.title}>Registra tu negocio</Text>
            <Text style={styles.subtitle}>Paso {paso} de 2 · {paso === 1 ? 'Tu negocio' : 'Tu cuenta'}</Text>
          </View>

          {/* Indicador de pasos */}
          <View style={styles.stepper}>
            <View style={[styles.step, styles.stepActive]} />
            <View style={[styles.step, paso === 2 && styles.stepActive]} />
          </View>

          {/* Paso 1: Negocio */}
          {paso === 1 && (
            <View style={styles.form}>
              <View style={styles.iconRow}>
                <Text style={styles.stepEmoji}>🏪</Text>
                <View>
                  <Text style={styles.stepTitle}>Datos del negocio</Text>
                  <Text style={styles.stepHint}>Cómo se llama tu bodega o tienda</Text>
                </View>
              </View>

              <Controller
                control={control}
                name="nombre_negocio"
                render={({ field: { onChange, value } }) => (
                  <Input
                    label="Nombre del negocio"
                    placeholder="Bodega San Martín"
                    leftIcon="storefront-outline"
                    onChangeText={onChange}
                    value={value}
                    error={errors.nombre_negocio?.message}
                    autoCapitalize="words"
                  />
                )}
              />

              {/* [v2.1] País del negocio (Perú por defecto) */}
              <Text style={styles.label}>País</Text>
              <View style={styles.paises}>
                {PAISES.map((p) => (
                  <TouchableOpacity
                    key={p.codigo}
                    style={[styles.pais, pais === p.codigo && styles.paisActivo]}
                    onPress={() => setValue('pais', p.codigo, { shouldValidate: false })}
                  >
                    <Text style={[styles.paisTexto, pais === p.codigo && styles.paisTextoActivo]}>{p.nombre}</Text>
                  </TouchableOpacity>
                ))}
              </View>

              <Controller
                control={control}
                name="ruc"
                render={({ field: { onChange, value } }) => (
                  <Input
                    label={tipoRuc(value || '', pais) ? `${etiqueta} · ${tipoRuc(value || '', pais)}` : `${etiqueta} del negocio`}
                    placeholder={PAISES.find((p) => p.codigo === pais)?.ejemplo}
                    leftIcon="document-text-outline"
                    keyboardType={pais === 'CL' ? 'default' : 'number-pad'}
                    autoCapitalize="characters"
                    maxLength={20}
                    onChangeText={onChange}
                    value={value}
                    error={errors.ruc?.message}
                  />
                )}
              />

              <Controller
                control={control}
                name="celular_negocio"
                render={({ field: { onChange, value } }) => (
                  <Input
                    label="Celular del negocio"
                    placeholder="987654321"
                    leftIcon="phone-portrait-outline"
                    keyboardType="phone-pad"
                    onChangeText={onChange}
                    value={value}
                    error={errors.celular_negocio?.message}
                  />
                )}
              />

              <Button title="Continuar" onPress={irPaso2} fullWidth size="lg" />
            </View>
          )}

          {/* Paso 2: Usuario */}
          {paso === 2 && (
            <View style={styles.form}>
              <View style={styles.iconRow}>
                <Text style={styles.stepEmoji}>👤</Text>
                <View>
                  <Text style={styles.stepTitle}>Tu cuenta de acceso</Text>
                  <Text style={styles.stepHint}>Para ingresar a la aplicación</Text>
                </View>
              </View>

              <Controller
                control={control}
                name="nombre_usuario"
                render={({ field: { onChange, value } }) => (
                  <Input
                    label="Tu nombre"
                    placeholder="Juan Pérez"
                    leftIcon="person-outline"
                    onChangeText={onChange}
                    value={value}
                    error={errors.nombre_usuario?.message}
                    autoCapitalize="words"
                  />
                )}
              />

              <Controller
                control={control}
                name="email"
                render={({ field: { onChange, value } }) => (
                  <Input
                    label="Correo electrónico"
                    placeholder="tu@correo.com"
                    leftIcon="mail-outline"
                    keyboardType="email-address"
                    onChangeText={onChange}
                    value={value}
                    error={errors.email?.message}
                  />
                )}
              />

              <Controller
                control={control}
                name="password"
                render={({ field: { onChange, value } }) => (
                  <Input
                    label="Contraseña"
                    placeholder="••••••••"
                    leftIcon="lock-closed-outline"
                    isPassword
                    onChangeText={onChange}
                    value={value}
                    error={errors.password?.message}
                  />
                )}
              />

              <Controller
                control={control}
                name="confirmar_password"
                render={({ field: { onChange, value } }) => (
                  <Input
                    label="Confirmar contraseña"
                    placeholder="••••••••"
                    leftIcon="lock-closed-outline"
                    isPassword
                    onChangeText={onChange}
                    value={value}
                    error={errors.confirmar_password?.message}
                  />
                )}
              />

              <View style={styles.trialBanner}>
                <Ionicons name="gift-outline" size={moderateScale(18)} color={Colors.secondary} />
                <Text style={styles.trialText}>
                  14 días de prueba gratis · 10 operaciones por día
                </Text>
              </View>

              <Button
                title="Crear mi negocio"
                onPress={handleSubmit(onSubmit)}
                loading={loading}
                fullWidth
                size="lg"
              />
            </View>
          )}

          {paso === 1 && (
            <View style={styles.footer}>
              <Text style={styles.footerText}>¿Ya tienes cuenta? </Text>
              <TouchableOpacity onPress={() => router.back()}>
                <Text style={styles.footerLink}>Ingresa aquí</Text>
              </TouchableOpacity>
            </View>
          )}
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  flex: { flex: 1 },
  scroll: { flexGrow: 1, padding: Spacing.xl },
  header: { marginBottom: Spacing.lg },
  back: { marginBottom: Spacing.md },
  title: { fontSize: Typography['2xl'], fontWeight: Typography.bold, color: Colors.textPrimary },
  subtitle: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: Spacing.xs },
  stepper: { flexDirection: 'row', gap: Spacing.sm, marginBottom: Spacing.xl },
  step: { flex: 1, height: 4, borderRadius: 2, backgroundColor: Colors.gray200 },
  stepActive: { backgroundColor: Colors.primary },
  form: {
    backgroundColor: Colors.white,
    borderRadius: 20,
    padding: Spacing.xl,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  iconRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.md, marginBottom: Spacing.xl },
  stepEmoji: { fontSize: moderateScale(32) },
  stepTitle: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  stepHint: { fontSize: Typography.sm, color: Colors.textSecondary },
  trialBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    backgroundColor: Colors.secondaryLight,
    padding: Spacing.md,
    borderRadius: 10,
    marginBottom: Spacing.base,
  },
  trialText: { fontSize: Typography.sm, color: Colors.secondary, fontWeight: Typography.medium, flex: 1 },
  footer: { flexDirection: 'row', justifyContent: 'center', marginTop: Spacing.xl },
  footerText: { fontSize: Typography.sm, color: Colors.textSecondary },
  footerLink: { fontSize: Typography.sm, color: Colors.primary, fontWeight: Typography.semibold },
  // [v2.1] selector de país
  label: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: Spacing.xs },
  paises: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.xs, marginBottom: Spacing.md },
  pais: { paddingVertical: Spacing.xs, paddingHorizontal: Spacing.md, borderRadius: Radius.full,
          borderWidth: 1, borderColor: Colors.gray200 },
  paisActivo: { borderColor: Colors.primary, backgroundColor: Colors.primary },
  paisTexto: { fontSize: Typography.sm, color: Colors.textPrimary },
  paisTextoActivo: { color: Colors.white, fontWeight: '600' },
});
