import React from 'react';
import {
  View, Text, StyleSheet, ScrollView, KeyboardAvoidingView,
  Platform, TouchableOpacity, Image, Alert,
} from 'react-native';
import { Linking } from 'react-native';
import { URL_WEB_PUBLICA } from '../../services/api';
import { useForm, Controller } from 'react-hook-form';
import { z } from 'zod';
import { zodResolver } from '@hookform/resolvers/zod';
import { useRouter } from 'expo-router';
import Toast from 'react-native-toast-message';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Input } from '../../components/common/Input';
import { Button } from '../../components/common/Button';
import { useAuthStore } from '../../store/authStore';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { Colors, Typography, Spacing, moderateScale } from '../../theme';

const schema = z.object({
  email: z.string().email('Email inválido'),
  password: z.string().min(6, 'Mínimo 6 caracteres'),
});
type FormData = z.infer<typeof schema>;

export default function LoginScreen() {
  const router = useRouter();
  const { login, loading } = useAuthStore();

  const { control, handleSubmit, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
  });

  const onSubmit = async (data: FormData, liberarDispositivo: boolean = false) => {
    try {
      await login(data.email, data.password, liberarDispositivo);
      // Login siempre se permite aunque el plan esté vencido (ver auth.py
      // backend) - se lee el estado recién guardado en el store para
      // navegar directo a /suscripcion en ese caso, en vez de mostrar el
      // dashboard un instante y que recién AuthGuard lo corrija (mismo
      // criterio que AuthGuard en _layout.tsx, sin el parpadeo).
      const { usuario, suscripcionEstado } = useAuthStore.getState();
      const planVencido =
        !usuario?.es_superadmin && (suscripcionEstado === 'VENCIDA' || suscripcionEstado === 'CANCELADA');
      router.replace(planVencido ? '/suscripcion' : '/(tabs)');
    } catch (e: any) {
      // [v2.1] Plan lleno: este celular no puede entrar. Se explica con un
      // diálogo (un Toast se pierde) y, si es administrador, se le ofrece
      // cerrar el dispositivo conectado hace más tiempo para poder entrar.
      const cuerpo = e?.response?.data;
      if (e?.response?.status === 409 && cuerpo?.codigo === 'LIMITE_DISPOSITIVOS') {
        const botones: any[] = [{ text: 'Entendido', style: 'cancel' }];
        if (cuerpo.puede_liberar && !liberarDispositivo) {
          botones.push({
            text: 'Cerrar el más antiguo y entrar',
            style: 'destructive',
            onPress: () => onSubmit(data, true),
          });
        }
        Alert.alert('Límite de dispositivos de tu plan', String(cuerpo.detail), botones);
        return;
      }
      const msg = mensajeErrorApi(e, 'Error al iniciar sesión');
      Toast.show({ type: 'error', text1: msg });
    }
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
        style={styles.flex}
      >
        <ScrollView
          contentContainerStyle={styles.scroll}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          {/* Logo */}
          <View style={styles.header}>
            <View style={styles.logoBox}>
              <Text style={styles.logoEmoji}>🏪</Text>
            </View>
            <Text style={styles.appName}>CaseritoAI</Text>
            <Text style={styles.tagline}>Gestiona fiados y proveedores sin errores</Text>
          </View>

          {/* Formulario */}
          <View style={styles.form}>
            <Text style={styles.title}>Ingresar</Text>

            <Controller
              control={control}
              name="email"
              render={({ field: { onChange, value } }) => (
                <Input
                  label="Correo electrónico"
                  placeholder="tu@correo.com"
                  keyboardType="email-address"
                  leftIcon="mail-outline"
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

            <Button
              title="Ingresar"
              onPress={handleSubmit((d) => onSubmit(d))}
              loading={loading}
              fullWidth
              size="lg"
            />
          </View>

          {/* Recuperar contraseña */}
          <TouchableOpacity
            style={styles.forgotBtn}
            onPress={() => router.push('/recuperar-password')}
          >
            <Text style={styles.forgotText}>¿Olvidaste tu contraseña?</Text>
          </TouchableOpacity>

          {/* [v2] Dueño con eliminación pendiente (30 días): recupera su cuenta en la web */}
          <TouchableOpacity
            style={styles.forgotBtn}
            onPress={() => Linking.openURL(`${URL_WEB_PUBLICA}/eliminar-cuenta`)}
          >
            <Text style={styles.forgotText}>Recuperar mi cuenta</Text>
          </TouchableOpacity>

          {/* Pie */}
          <View style={styles.footer}>
            <Text style={styles.footerText}>¿No tienes cuenta? </Text>
            <TouchableOpacity onPress={() => router.push('/register')}>
              <Text style={styles.footerLink}>Registra tu negocio</Text>
            </TouchableOpacity>
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  flex: { flex: 1 },
  scroll: { flexGrow: 1, padding: Spacing.xl, justifyContent: 'center' },
  header: { alignItems: 'center', marginBottom: Spacing['3xl'] },
  logoBox: {
    width: moderateScale(80),
    height: moderateScale(80),
    borderRadius: moderateScale(20),
    backgroundColor: Colors.primaryLight,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: Spacing.base,
  },
  logoEmoji: { fontSize: moderateScale(40) },
  appName: {
    fontSize: Typography['3xl'],
    fontWeight: Typography.extrabold,
    color: Colors.primary,
  },
  tagline: {
    fontSize: Typography.sm,
    color: Colors.textSecondary,
    marginTop: Spacing.xs,
    textAlign: 'center',
  },
  form: {
    backgroundColor: Colors.white,
    borderRadius: 20,
    padding: Spacing.xl,
    marginBottom: Spacing.xl,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  title: {
    fontSize: Typography.xl,
    fontWeight: Typography.bold,
    color: Colors.textPrimary,
    marginBottom: Spacing.xl,
  },
  forgotBtn: { alignItems: 'center', marginBottom: Spacing.lg },
  forgotText: { fontSize: Typography.sm, color: Colors.primary, textDecorationLine: 'underline' },
  footer: { flexDirection: 'row', justifyContent: 'center' },
  footerText: { fontSize: Typography.sm, color: Colors.textSecondary },
  footerLink: { fontSize: Typography.sm, color: Colors.primary, fontWeight: Typography.semibold },
});
