import React, { useState } from 'react';
import {
  View, Text, StyleSheet, TouchableOpacity, Alert,
  KeyboardAvoidingView, Platform, ScrollView,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import * as SecureStore from 'expo-secure-store';
import Toast from 'react-native-toast-message';

import { authApi } from '../src/services/api';
import { Input } from '../src/components/common/Input';
import { Button } from '../src/components/common/Button';
import { Card } from '../src/components/common/Card';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../src/theme';

export default function CambiarPasswordScreen() {
  const router = useRouter();
  const [passwordActual, setPasswordActual] = useState('');
  const [passwordNuevo, setPasswordNuevo] = useState('');
  const [passwordConfirm, setPasswordConfirm] = useState('');
  const [showActual, setShowActual] = useState(false);
  const [showNuevo, setShowNuevo] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [loading, setLoading] = useState(false);

  const handleCambiar = () => {
    if (!passwordActual || !passwordNuevo || !passwordConfirm) {
      Toast.show({ type: 'error', text1: 'Completa todos los campos' });
      return;
    }
    if (passwordNuevo.length < 6) {
      Toast.show({ type: 'error', text1: 'La nueva contraseña debe tener al menos 6 caracteres' });
      return;
    }
    if (passwordNuevo !== passwordConfirm) {
      Toast.show({ type: 'error', text1: 'Las contraseñas nuevas no coinciden' });
      return;
    }

    Alert.alert(
      'Cambiar contraseña',
      'Al cambiar la contraseña, todos los dispositivos conectados a este negocio cerrarán sesión automáticamente. ¿Continuar?',
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Sí, cambiar',
          style: 'destructive',
          onPress: async () => {
            setLoading(true);
            try {
              await authApi.cambiarPassword(passwordActual, passwordNuevo);
              // Borrar token local → redirigir a login
              await SecureStore.deleteItemAsync('access_token');
              Toast.show({ type: 'success', text1: 'Contraseña cambiada', text2: 'Inicia sesión con tu nueva contraseña' });
              setTimeout(() => router.replace('/login'), 1200);
            } catch (e: any) {
              const msg = e.response?.data?.detail || 'Error al cambiar contraseña';
              Toast.show({ type: 'error', text1: msg });
            } finally {
              setLoading(false);
            }
          },
        },
      ]
    );
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
      >
        <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">

          {/* Header */}
          <View style={styles.header}>
            <TouchableOpacity onPress={() => router.back()}>
              <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
            </TouchableOpacity>
            <Text style={styles.headerTitle}>Cambiar contraseña</Text>
            <View style={{ width: moderateScale(22) }} />
          </View>

          {/* Aviso */}
          <Card style={styles.avisoCard}>
            <View style={styles.avisoRow}>
              <Ionicons name="warning-outline" size={moderateScale(20)} color={Colors.warning} />
              <Text style={styles.avisoText}>
                Al cambiar la contraseña, <Text style={styles.avisoNegrita}>todos los dispositivos</Text> vinculados
                a este negocio tendrán que volver a iniciar sesión.
              </Text>
            </View>
          </Card>

          {/* Formulario */}
          <Card style={styles.formCard}>
            <Text style={styles.formTitle}>Contraseña actual</Text>
            <View style={styles.inputWrapper}>
              <Input
                placeholder="Tu contraseña actual"
                value={passwordActual}
                onChangeText={setPasswordActual}
                secureTextEntry={!showActual}
              />
              <TouchableOpacity style={styles.eyeBtn} onPress={() => setShowActual(v => !v)}>
                <Ionicons name={showActual ? 'eye-off' : 'eye'} size={moderateScale(20)} color={Colors.textSecondary} />
              </TouchableOpacity>
            </View>

            <Text style={[styles.formTitle, { marginTop: Spacing.md }]}>Nueva contraseña</Text>
            <View style={styles.inputWrapper}>
              <Input
                placeholder="Mínimo 6 caracteres"
                value={passwordNuevo}
                onChangeText={setPasswordNuevo}
                secureTextEntry={!showNuevo}
              />
              <TouchableOpacity style={styles.eyeBtn} onPress={() => setShowNuevo(v => !v)}>
                <Ionicons name={showNuevo ? 'eye-off' : 'eye'} size={moderateScale(20)} color={Colors.textSecondary} />
              </TouchableOpacity>
            </View>

            {/* Indicador de fuerza */}
            {passwordNuevo.length > 0 && (
              <View style={styles.fuerzaRow}>
                {[1, 2, 3].map(n => (
                  <View
                    key={n}
                    style={[styles.fuerzaBarra, {
                      backgroundColor: passwordNuevo.length >= n * 3
                        ? passwordNuevo.length >= 8 ? Colors.secondary : Colors.warning
                        : Colors.border,
                    }]}
                  />
                ))}
                <Text style={styles.fuerzaLabel}>
                  {passwordNuevo.length < 6 ? 'Débil' : passwordNuevo.length < 8 ? 'Aceptable' : 'Fuerte'}
                </Text>
              </View>
            )}

            <Text style={[styles.formTitle, { marginTop: Spacing.md }]}>Confirmar nueva contraseña</Text>
            <View style={styles.inputWrapper}>
              <Input
                placeholder="Repite la nueva contraseña"
                value={passwordConfirm}
                onChangeText={setPasswordConfirm}
                secureTextEntry={!showConfirm}
              />
              <TouchableOpacity style={styles.eyeBtn} onPress={() => setShowConfirm(v => !v)}>
                <Ionicons name={showConfirm ? 'eye-off' : 'eye'} size={moderateScale(20)} color={Colors.textSecondary} />
              </TouchableOpacity>
            </View>
            {passwordConfirm.length > 0 && passwordNuevo !== passwordConfirm && (
              <Text style={styles.noCoincide}>Las contraseñas no coinciden</Text>
            )}
          </Card>

          <Button
            title="Cambiar contraseña"
            onPress={handleCambiar}
            loading={loading}
            fullWidth
            size="lg"
          />

        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  scroll: { padding: Spacing.base, gap: Spacing.base, paddingBottom: Spacing['3xl'] },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: Spacing.xs },
  headerTitle: { fontSize: Typography.xl, fontWeight: Typography.bold as any, color: Colors.textPrimary },
  avisoCard: { borderLeftWidth: 3, borderLeftColor: Colors.warning },
  avisoRow: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'flex-start' },
  avisoText: { fontSize: Typography.sm, color: Colors.textSecondary, flex: 1 },
  avisoNegrita: { fontWeight: '700', color: Colors.textPrimary },
  formCard: { gap: Spacing.sm },
  formTitle: { fontSize: Typography.sm, fontWeight: '600', color: Colors.textPrimary, marginBottom: 2 },
  inputWrapper: { position: 'relative' },
  eyeBtn: { position: 'absolute', right: Spacing.md, top: 0, bottom: 0, justifyContent: 'center' },
  fuerzaRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, marginTop: 4 },
  fuerzaBarra: { flex: 1, height: 3, borderRadius: 2 },
  fuerzaLabel: { fontSize: Typography.xs, color: Colors.textSecondary, minWidth: 60 },
  noCoincide: { fontSize: Typography.xs, color: Colors.danger, marginTop: 2 },
});
