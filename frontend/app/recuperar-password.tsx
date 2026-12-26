/**
 * Pantalla de recuperación de contraseña — solo para administradores.
 *
 * Paso 1: Ingresar email → se envía código de 6 dígitos al correo del admin
 * Paso 2: Ingresar código + nueva contraseña + confirmar → contraseña actualizada
 *
 * Flujo de error intencionalmente genérico: el backend no revela si el email
 * existe o si el usuario es admin.
 */
import React, { useState, useRef } from 'react';
import {
  View,
  Text,
  TextInput,
  TouchableOpacity,
  StyleSheet,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  ActivityIndicator,
  Alert,
} from 'react-native';
import { router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { authApi } from '../src/services/api';
import { Colors } from '../src/theme';
import { SafeAreaView } from 'react-native-safe-area-context';

type Step = 'email' | 'codigo';

export default function RecuperarPasswordScreen() {
  const [step, setStep] = useState<Step>('email');
  const [loading, setLoading] = useState(false);

  // Paso 1
  const [email, setEmail] = useState('');

  // Paso 2
  const [codigo, setCodigo] = useState('');
  const [passwordNuevo, setPasswordNuevo] = useState('');
  const [confirmar, setConfirmar] = useState('');
  const [mostrarPass, setMostrarPass] = useState(false);

  // Refs para inputs del código (6 dígitos individuales)
  const codeRefs = useRef<(TextInput | null)[]>([]);
  const [digits, setDigits] = useState<string[]>(['', '', '', '', '', '']);

  const handleDigit = (text: string, idx: number) => {
    const d = text.replace(/\D/g, '').slice(-1);
    const next = [...digits];
    next[idx] = d;
    setDigits(next);
    setCodigo(next.join(''));
    if (d && idx < 5) {
      codeRefs.current[idx + 1]?.focus();
    }
  };

  const handleDigitKey = (key: string, idx: number) => {
    if (key === 'Backspace' && !digits[idx] && idx > 0) {
      codeRefs.current[idx - 1]?.focus();
    }
  };

  // ── Paso 1: Solicitar código ───────────────────────────────────────────────
  const solicitarCodigo = async () => {
    const emailTrim = email.trim().toLowerCase();
    if (!emailTrim || !emailTrim.includes('@')) {
      Alert.alert('Email inválido', 'Ingresa un correo electrónico válido.');
      return;
    }
    setLoading(true);
    try {
      await authApi.recuperarPassword(emailTrim);
      // Respuesta siempre genérica — pasar al paso 2 pase lo que pase
      setStep('codigo');
    } catch {
      // Aunque falle la red, igual mostrar paso 2 (el backend es genérico de todas formas)
      Alert.alert('Error de conexión', 'No se pudo conectar con el servidor. Verifica tu conexión.');
    } finally {
      setLoading(false);
    }
  };

  // ── Paso 2: Confirmar recuperación ────────────────────────────────────────
  const confirmarRecuperacion = async () => {
    const codigoTrim = digits.join('');
    if (codigoTrim.length < 6) {
      Alert.alert('Código incompleto', 'Ingresa los 6 dígitos del código.');
      return;
    }
    if (passwordNuevo.length < 6) {
      Alert.alert('Contraseña muy corta', 'La contraseña debe tener al menos 6 caracteres.');
      return;
    }
    if (passwordNuevo !== confirmar) {
      Alert.alert('No coinciden', 'Las contraseñas no coinciden.');
      return;
    }
    setLoading(true);
    try {
      await authApi.confirmarRecuperacion(email.trim().toLowerCase(), codigoTrim, passwordNuevo);
      Alert.alert(
        '¡Contraseña actualizada!',
        'Tu contraseña fue cambiada correctamente. Inicia sesión con tu nueva contraseña.',
        [{ text: 'Iniciar sesión', onPress: () => router.replace('/login') }]
      );
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      Alert.alert('Error', detail || 'Código inválido o expirado. Solicita uno nuevo.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: Colors.background }} edges={['top', 'bottom']}>
    <KeyboardAvoidingView
      behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
      style={styles.kav}
    >
      <ScrollView
        contentContainerStyle={styles.scroll}
        keyboardShouldPersistTaps="handled"
      >
        {/* Back */}
        <TouchableOpacity style={styles.back} onPress={() => {
          if (step === 'codigo') setStep('email');
          else router.back();
        }}>
          <Ionicons name="arrow-back" size={22} color={Colors.textPrimary} />
          <Text style={styles.backText}>{step === 'codigo' ? 'Cambiar email' : 'Volver'}</Text>
        </TouchableOpacity>

        {/* Header */}
        <View style={styles.header}>
          <View style={styles.iconContainer}>
            <Ionicons name="lock-closed" size={32} color="#FFFFFF" />
          </View>
          <Text style={styles.title}>Recuperar contraseña</Text>
          <Text style={styles.subtitle}>
            {step === 'email'
              ? 'Solo el administrador puede recuperar su contraseña.'
              : `Revisa tu correo ${email} y escribe el código que te enviamos. Si no aparece, mira en «Spam» o «Promociones».`}
          </Text>
        </View>

        {/* Paso 1 — Email */}
        {step === 'email' && (
          <View style={styles.card}>
            <Text style={styles.label}>Correo del administrador</Text>
            <TextInput
              style={styles.input}
              placeholder="admin@tucorreo.com"
              placeholderTextColor={Colors.textSecondary}
              value={email}
              onChangeText={setEmail}
              keyboardType="email-address"
              autoCapitalize="none"
              autoCorrect={false}
              returnKeyType="send"
              onSubmitEditing={solicitarCodigo}
            />

            <View style={styles.infoBox}>
              <Ionicons name="information-circle-outline" size={16} color={Colors.primary} />
              <Text style={styles.infoText}>
                El código tiene validez de 15 minutos y solo puede usarse una vez.
              </Text>
            </View>

            <TouchableOpacity
              style={[styles.btn, loading && styles.btnDisabled]}
              onPress={solicitarCodigo}
              disabled={loading}
            >
              {loading
                ? <ActivityIndicator color="#FFF" />
                : <Text style={styles.btnText}>Enviar código</Text>}
            </TouchableOpacity>
          </View>
        )}

        {/* Paso 2 — Código + nueva contraseña */}
        {step === 'codigo' && (
          <View style={styles.card}>
            {/* Dígitos del código */}
            <Text style={styles.label}>Código de 6 dígitos</Text>
            <View style={styles.codeRow}>
              {digits.map((d, i) => (
                <TextInput
                  key={i}
                  ref={(r) => { codeRefs.current[i] = r; }}
                  style={[styles.codeInput, d ? styles.codeInputFilled : null]}
                  value={d}
                  onChangeText={(t) => handleDigit(t, i)}
                  onKeyPress={({ nativeEvent }) => handleDigitKey(nativeEvent.key, i)}
                  keyboardType="number-pad"
                  maxLength={1}
                  textAlign="center"
                  selectTextOnFocus
                />
              ))}
            </View>

            {/* Nueva contraseña */}
            <Text style={[styles.label, { marginTop: 20 }]}>Nueva contraseña</Text>
            <View style={styles.passRow}>
              <TextInput
                style={[styles.input, { flex: 1, marginBottom: 0 }]}
                placeholder="Mínimo 6 caracteres"
                placeholderTextColor={Colors.textSecondary}
                value={passwordNuevo}
                onChangeText={setPasswordNuevo}
                secureTextEntry={!mostrarPass}
                autoCapitalize="none"
              />
              <TouchableOpacity
                style={styles.eyeBtn}
                onPress={() => setMostrarPass(!mostrarPass)}
              >
                <Ionicons
                  name={mostrarPass ? 'eye-off-outline' : 'eye-outline'}
                  size={20}
                  color={Colors.textSecondary}
                />
              </TouchableOpacity>
            </View>

            <Text style={[styles.label, { marginTop: 12 }]}>Confirmar contraseña</Text>
            <TextInput
              style={styles.input}
              placeholder="Repite la nueva contraseña"
              placeholderTextColor={Colors.textSecondary}
              value={confirmar}
              onChangeText={setConfirmar}
              secureTextEntry={!mostrarPass}
              autoCapitalize="none"
            />

            <TouchableOpacity
              style={[styles.btn, loading && styles.btnDisabled]}
              onPress={confirmarRecuperacion}
              disabled={loading}
            >
              {loading
                ? <ActivityIndicator color="#FFF" />
                : <Text style={styles.btnText}>Cambiar contraseña</Text>}
            </TouchableOpacity>

            {/* Reenviar */}
            <TouchableOpacity
              style={styles.resendBtn}
              onPress={() => {
                setDigits(['', '', '', '', '', '']);
                setCodigo('');
                setStep('email');
              }}
            >
              <Text style={styles.resendText}>¿No recibiste el código? Solicitar de nuevo</Text>
            </TouchableOpacity>
          </View>
        )}
      </ScrollView>
    </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  kav: {
    flex: 1,
    backgroundColor: Colors.background,
  },
  scroll: {
    flexGrow: 1,
    padding: 20,
    paddingBottom: 40,
  },
  back: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    marginBottom: 24,
    marginTop: 8,
  },
  backText: {
    color: Colors.textPrimary,
    fontSize: 15,
  },
  header: {
    alignItems: 'center',
    marginBottom: 28,
  },
  iconContainer: {
    width: 72,
    height: 72,
    borderRadius: 36,
    backgroundColor: Colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 16,
  },
  title: {
    fontSize: 22,
    fontWeight: '700',
    color: Colors.textPrimary,
    textAlign: 'center',
    marginBottom: 8,
  },
  subtitle: {
    fontSize: 14,
    color: Colors.textSecondary,
    textAlign: 'center',
    lineHeight: 20,
    paddingHorizontal: 12,
  },
  card: {
    backgroundColor: Colors.surface,
    borderRadius: 16,
    padding: 20,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  label: {
    fontSize: 13,
    fontWeight: '600',
    color: Colors.textPrimary,
    marginBottom: 8,
  },
  input: {
    backgroundColor: Colors.background,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: 10,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 15,
    color: Colors.textPrimary,
    marginBottom: 12,
  },
  passRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 8,
    gap: 8,
  },
  eyeBtn: {
    padding: 12,
    backgroundColor: Colors.background,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: 10,
  },
  infoBox: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 8,
    backgroundColor: `${Colors.primary}15`,
    borderRadius: 8,
    padding: 10,
    marginBottom: 16,
  },
  infoText: {
    flex: 1,
    fontSize: 12,
    color: Colors.primary,
    lineHeight: 17,
  },
  btn: {
    backgroundColor: Colors.primary,
    borderRadius: 12,
    paddingVertical: 14,
    alignItems: 'center',
    marginTop: 4,
  },
  btnDisabled: {
    opacity: 0.6,
  },
  btnText: {
    color: '#FFFFFF',
    fontSize: 15,
    fontWeight: '700',
  },
  // Código 6 dígitos
  codeRow: {
    flexDirection: 'row',
    gap: 8,
    justifyContent: 'center',
    marginBottom: 4,
  },
  codeInput: {
    flex: 1,
    maxWidth: 44,
    height: 52,
    backgroundColor: Colors.background,
    borderWidth: 1.5,
    borderColor: Colors.border,
    borderRadius: 10,
    fontSize: 22,
    fontWeight: '700',
    color: Colors.textPrimary,
  },
  codeInputFilled: {
    borderColor: Colors.primary,
    backgroundColor: `${Colors.primary}10`,
  },
  resendBtn: {
    marginTop: 16,
    alignItems: 'center',
    paddingVertical: 8,
  },
  resendText: {
    color: Colors.primary,
    fontSize: 13,
    textDecorationLine: 'underline',
  },
});
