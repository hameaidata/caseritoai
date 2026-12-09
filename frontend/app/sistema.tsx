/**
 * Configuración del sistema — SOLO visible para es_superadmin (el dueño de
 * CaseritoAI, no un admin de negocio cliente). Permite editar en caliente,
 * desde la BD, las claves de Culqi/OpenAI y los precios de planes, sin
 * tocar variables de entorno de Lambda ni redeploy.
 *
 * El backend ya rechaza esto con 403 si el usuario no es es_superadmin
 * (ver _solo_superadmin en admin.py) — este chequeo en el front es solo
 * para no mostrar la pantalla, no reemplaza esa protección.
 */
import React, { useEffect, useState } from 'react';
import {
  View,
  Text,
  TextInput,
  TouchableOpacity,
  StyleSheet,
  ScrollView,
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { sistemaApi } from '../src/services/api';
import { useAuthStore } from '../src/store/authStore';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../src/theme';

interface FormState {
  openai_api_key: string;
  culqi_public_key: string;
  culqi_secret_key: string;
  trial_days: string;
  trial_operations_per_day: string;
  max_dispositivos_por_negocio: string;
  plan_1_dispositivo_soles: string;
  plan_3_dispositivos_soles: string;
  plan_5_dispositivos_soles: string;
  plan_10_dispositivos_soles: string;
}

const FORM_VACIO: FormState = {
  openai_api_key: '',
  culqi_public_key: '',
  culqi_secret_key: '',
  trial_days: '',
  trial_operations_per_day: '',
  max_dispositivos_por_negocio: '',
  plan_1_dispositivo_soles: '',
  plan_3_dispositivos_soles: '',
  plan_5_dispositivos_soles: '',
  plan_10_dispositivos_soles: '',
};

export default function SistemaScreen() {
  const router = useRouter();
  const usuario = useAuthStore((s) => s.usuario);

  const [cargando, setCargando] = useState(true);
  const [guardando, setGuardando] = useState(false);
  const [mostrarClaves, setMostrarClaves] = useState(false);
  const [form, setForm] = useState<FormState>(FORM_VACIO);

  useEffect(() => {
    if (!usuario?.es_superadmin) return; // el guard de abajo ya bloquea la vista
    cargar();
  }, []);

  const cargar = async () => {
    setCargando(true);
    try {
      const res = await sistemaApi.obtener();
      setForm({
        openai_api_key: res.data.openai_api_key || '',
        culqi_public_key: res.data.culqi_public_key || '',
        culqi_secret_key: res.data.culqi_secret_key || '',
        trial_days: String(res.data.trial_days ?? ''),
        trial_operations_per_day: String(res.data.trial_operations_per_day ?? ''),
        max_dispositivos_por_negocio: String(res.data.max_dispositivos_por_negocio ?? ''),
        plan_1_dispositivo_soles: centavosASoles(res.data.plan_1_dispositivo_cents),
        plan_3_dispositivos_soles: centavosASoles(res.data.plan_3_dispositivos_cents),
        plan_5_dispositivos_soles: centavosASoles(res.data.plan_5_dispositivos_cents),
        plan_10_dispositivos_soles: centavosASoles(res.data.plan_10_dispositivos_cents),
      });
    } catch {
      Toast.show({ type: 'error', text1: 'No se pudo cargar la configuración' });
    } finally {
      setCargando(false);
    }
  };

  const guardar = async () => {
    setGuardando(true);
    try {
      await sistemaApi.actualizar({
        // [v2.1] La clave llega enmascarada ("sk-proj-…abcd"); el backend ignora
        // el valor si no se cambió. Culqi y precios se manejan en "Planes, Culqi e IA".
        openai_api_key: form.openai_api_key.trim(),
        trial_days: enteroOUndefined(form.trial_days),
        trial_operations_per_day: enteroOUndefined(form.trial_operations_per_day),
        max_dispositivos_por_negocio: enteroOUndefined(form.max_dispositivos_por_negocio),
      });
      Toast.show({ type: 'success', text1: 'Configuración guardada' });
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      Toast.show({ type: 'error', text1: 'No se pudo guardar', text2: detail });
    } finally {
      setGuardando(false);
    }
  };

  // Guard: si por alguna razón se navega acá sin ser superadmin, no se
  // renderiza nada (el backend igual rechazaría cualquier request).
  if (!usuario?.es_superadmin) {
    return (
      <SafeAreaView style={styles.safe}>
        <View style={styles.bloqueado}>
          <Ionicons name="lock-closed" size={moderateScale(40)} color={Colors.textSecondary} />
          <Text style={styles.bloqueadoTexto}>No tienes acceso a esta pantalla</Text>
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}>
          <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <Text style={styles.title}>Configuración del sistema</Text>
        <View style={{ width: moderateScale(22) }} />
      </View>

      {cargando ? (
        <ActivityIndicator style={{ marginTop: Spacing.xl }} color={Colors.primary} />
      ) : (
        <KeyboardAvoidingView
          style={{ flex: 1 }}
          behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        >
          <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
            <View style={styles.avisoBox}>
              <Ionicons name="warning-outline" size={moderateScale(18)} color={Colors.warning} />
              <Text style={styles.avisoTexto}>
                Estas claves aplican a toda la plataforma, no a un solo negocio.
                Solo tú (dueño de CaseritoAI) puedes ver esta pantalla.
              </Text>
            </View>

            {/* ── OpenAI ── */}
            <Text style={styles.seccion}>OpenAI (fallback global de voz)</Text>
            <Text style={styles.ayuda}>
              Se usa solo si un negocio no configuró su propia clave. Cada negocio
              puede poner la suya desde su propia pantalla de configuración.
            </Text>
            <CampoClave
              valor={form.openai_api_key}
              onChange={(v) => setForm((f) => ({ ...f, openai_api_key: v }))}
              placeholder="sk-..."
              mostrar={mostrarClaves}
            />

            {/* [v2.1] Planes, cuentas Culqi, minutos de voz y modelos de IA: pantalla propia */}
            <TouchableOpacity style={[styles.btnGuardar, { marginTop: Spacing.lg }]} onPress={() => router.push('/planes-admin')}>
              <Text style={styles.btnGuardarTexto}>Planes, cobro Culqi e IA</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={styles.toggleClaves}
              onPress={() => setMostrarClaves((v) => !v)}
            >
              <Ionicons
                name={mostrarClaves ? 'eye-off-outline' : 'eye-outline'}
                size={moderateScale(16)}
                color={Colors.primary}
              />
              <Text style={styles.toggleClavesTexto}>
                {mostrarClaves ? 'Ocultar clave' : 'Mostrar clave'}
              </Text>
            </TouchableOpacity>

            {/* ── Trial y límites ── */}
            <Text style={styles.seccion}>Prueba gratuita</Text>
            <Text style={styles.label}>Días de prueba</Text>
            <TextInput
              style={styles.input}
              value={form.trial_days}
              onChangeText={(v) => setForm((f) => ({ ...f, trial_days: soloDigitos(v) }))}
              keyboardType="number-pad"
            />
            <Text style={styles.ayuda}>
              En la prueba la voz es ilimitada y los celulares son los del plan de prueba (Bodega: 1), que se elige en
              "Planes, cobro Culqi e IA". Si hay plan de prueba elegido, el tope diario de abajo no se aplica.
              Al terminar la prueba se bloquea toda la app hasta que el negocio se suscriba.
            </Text>
            <Text style={styles.label}>Operaciones por día en prueba</Text>
            <TextInput
              style={styles.input}
              value={form.trial_operations_per_day}
              onChangeText={(v) => setForm((f) => ({ ...f, trial_operations_per_day: soloDigitos(v) }))}
              keyboardType="number-pad"
            />
            <Text style={styles.label}>Dispositivos por negocio (default)</Text>
            <TextInput
              style={styles.input}
              value={form.max_dispositivos_por_negocio}
              onChangeText={(v) => setForm((f) => ({ ...f, max_dispositivos_por_negocio: soloDigitos(v) }))}
              keyboardType="number-pad"
            />

            <TouchableOpacity
              style={[styles.btnGuardar, guardando && styles.btnDisabled]}
              onPress={guardar}
              disabled={guardando}
            >
              {guardando ? (
                <ActivityIndicator color={Colors.white} />
              ) : (
                <Text style={styles.btnGuardarTexto}>Guardar cambios</Text>
              )}
            </TouchableOpacity>
          </ScrollView>
        </KeyboardAvoidingView>
      )}
    </SafeAreaView>
  );
}

// ── Campo reutilizable para claves sensibles (con toggle de mostrar/ocultar) ──
function CampoClave({
  valor,
  onChange,
  placeholder,
  mostrar,
}: {
  valor: string;
  onChange: (v: string) => void;
  placeholder: string;
  mostrar: boolean;
}) {
  return (
    <TextInput
      style={styles.input}
      value={valor}
      onChangeText={onChange}
      placeholder={placeholder}
      placeholderTextColor={Colors.textSecondary}
      autoCapitalize="none"
      autoCorrect={false}
      secureTextEntry={!mostrar}
    />
  );
}

// ── Helpers ──────────────────────────────────────────────────────────────────
function centavosASoles(cents: number | undefined): string {
  if (cents === undefined || cents === null) return '';
  return (cents / 100).toFixed(2);
}

function solesACentavos(soles: string): number | undefined {
  const n = parseFloat(soles);
  if (isNaN(n)) return undefined;
  return Math.round(n * 100);
}

function enteroOUndefined(valor: string): number | undefined {
  const n = parseInt(valor, 10);
  return isNaN(n) ? undefined : n;
}

function soloDigitos(v: string): string {
  return v.replace(/\D/g, '');
}

function soloDecimal(v: string): string {
  return v.replace(/[^0-9.]/g, '');
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
    backgroundColor: Colors.background,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: Spacing.base,
    paddingVertical: Spacing.md,
  },
  title: {
    fontSize: Typography.lg,
    fontWeight: Typography.semibold,
    color: Colors.textPrimary,
  },
  bloqueado: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: Spacing.sm,
    paddingHorizontal: Spacing.xl,
  },
  bloqueadoTexto: {
    fontSize: Typography.sm,
    color: Colors.textSecondary,
    textAlign: 'center',
  },
  scroll: {
    padding: Spacing.base,
    paddingBottom: Spacing.xl * 2,
  },
  avisoBox: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.sm,
    backgroundColor: Colors.warningLight,
    borderRadius: Radius.md,
    padding: Spacing.md,
    marginBottom: Spacing.lg,
  },
  avisoTexto: {
    flex: 1,
    fontSize: Typography.xs,
    color: Colors.textPrimary,
    lineHeight: moderateScale(17),
  },
  seccion: {
    fontSize: Typography.sm,
    fontWeight: Typography.semibold,
    color: Colors.textPrimary,
    marginTop: Spacing.lg,
    marginBottom: Spacing.xs,
  },
  ayuda: {
    fontSize: Typography.xs,
    color: Colors.textSecondary,
    marginBottom: Spacing.sm,
    lineHeight: moderateScale(16),
  },
  label: {
    fontSize: Typography.xs,
    fontWeight: Typography.semibold,
    color: Colors.textSecondary,
    marginTop: Spacing.sm,
    marginBottom: Spacing.xs,
  },
  input: {
    backgroundColor: Colors.white,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: Radius.md,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm,
    fontSize: Typography.sm,
    color: Colors.textPrimary,
  },
  toggleClaves: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.xs,
    marginTop: Spacing.sm,
    alignSelf: 'flex-start',
  },
  toggleClavesTexto: {
    fontSize: Typography.xs,
    color: Colors.primary,
    fontWeight: Typography.semibold,
  },
  btnGuardar: {
    backgroundColor: Colors.primary,
    borderRadius: Radius.md,
    paddingVertical: Spacing.md,
    alignItems: 'center',
    marginTop: Spacing.xl,
  },
  btnDisabled: {
    opacity: 0.6,
  },
  btnGuardarTexto: {
    color: Colors.white,
    fontSize: Typography.sm,
    fontWeight: Typography.semibold,
  },
});
