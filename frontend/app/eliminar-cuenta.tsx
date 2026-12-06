/**
 * [v2] Eliminar mi cuenta — política de Google Play (User Data policy).
 *
 * [APRENDE] Google exige que una app que permite crear cuentas ofrezca
 * eliminarlas DESDE LA APP (además de una página web). Esta pantalla llama a
 * POST /api/v1/cuenta/eliminar (backend/app/api/v1/endpoints/cuenta.py):
 *  - dueño del negocio → se cierra el acceso de todos ya y los datos se borran
 *    a los 30 días (puede cancelar en la web /eliminar-cuenta);
 *  - empleado → se elimina solo su cuenta, de inmediato.
 * Se pide la contraseña y escribir ELIMINAR para evitar toques accidentales.
 */
import React, { useState } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, ScrollView,
  ActivityIndicator, Alert, KeyboardAvoidingView, Platform,
} from 'react-native';
import { router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { SafeAreaView } from 'react-native-safe-area-context';
import { cuentaApi } from '../src/services/api';
import { useAuthStore } from '../src/store/authStore';
import { mensajeErrorApi } from '../src/utils/mensajeErrorApi';
import { Colors } from '../src/theme';

export default function EliminarCuentaScreen() {
  const usuario = useAuthStore((s) => s.usuario);
  const cerrarSesionLocal = useAuthStore((s) => s.cerrarSesionLocal);
  const [password, setPassword] = useState('');
  const [confirmacion, setConfirmacion] = useState('');
  const [enviando, setEnviando] = useState(false);

  const esDueno = !!usuario?.es_admin;
  const listo = password.length > 0 && confirmacion.trim().toUpperCase() === 'ELIMINAR';

  const eliminar = () => {
    Alert.alert(
      '¿Eliminar tu cuenta?',
      esDueno
        ? 'Se cerrará el acceso de TODOS los usuarios de tu negocio ahora mismo, y todos los datos se borrarán definitivamente en 30 días.'
        : 'Tu cuenta se eliminará ahora mismo. Esta acción no se puede deshacer.',
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Eliminar', style: 'destructive', onPress: async () => {
            setEnviando(true);
            try {
              const { data } = await cuentaApi.eliminar(password, confirmacion);
              Alert.alert('Cuenta eliminada', data?.mensaje ?? 'Listo.', [
                { text: 'Entendido', onPress: () => { cerrarSesionLocal(); router.replace('/login'); } },
              ]);
            } catch (e: any) {
              Alert.alert('No se pudo eliminar', mensajeErrorApi(e, 'Revisa tu contraseña e intenta de nuevo.'));
            } finally {
              setEnviando(false);
            }
          },
        },
      ],
    );
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()} accessibilityLabel="Volver">
          <Ionicons name="arrow-back" size={22} color={Colors.textPrimary} />
        </TouchableOpacity>
        <Text style={styles.titulo}>Eliminar mi cuenta</Text>
        <View style={{ width: 22 }} />
      </View>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
          <View style={styles.aviso}>
            <Ionicons name="warning-outline" size={22} color={Colors.danger} />
            <Text style={styles.avisoTexto}>
              {esDueno
                ? 'Eres el dueño del negocio: se eliminará el negocio completo (clientes, ventas, fiados, inventario, proveedores y usuarios). El acceso se cierra hoy y los datos se borran definitivamente a los 30 días. Durante ese plazo puedes recuperarlo desde "Recuperar mi cuenta" en la pantalla de inicio.'
                : 'Se eliminará solo tu cuenta, de inmediato. Las ventas que registraste pertenecen al negocio y las conserva su dueño.'}
            </Text>
          </View>

          <Text style={styles.label}>Tu contraseña</Text>
          <TextInput style={styles.input} secureTextEntry value={password} onChangeText={setPassword}
            autoCapitalize="none" placeholder="Contraseña" placeholderTextColor={Colors.textSecondary} />

          <Text style={styles.label}>Escribe ELIMINAR para confirmar</Text>
          <TextInput style={styles.input} value={confirmacion} onChangeText={setConfirmacion}
            autoCapitalize="characters" placeholder="ELIMINAR" placeholderTextColor={Colors.textSecondary} />

          <TouchableOpacity style={[styles.boton, (!listo || enviando) && styles.botonInactivo]}
            disabled={!listo || enviando} onPress={eliminar} accessibilityRole="button">
            {enviando ? <ActivityIndicator color="#fff" /> : <Text style={styles.botonTexto}>Eliminar mi cuenta</Text>}
          </TouchableOpacity>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingVertical: 12 },
  titulo: { fontSize: 17, fontWeight: '700', color: Colors.textPrimary },
  scroll: { padding: 20, paddingBottom: 48 },
  aviso: { flexDirection: 'row', gap: 10, backgroundColor: Colors.dangerLight, borderRadius: 12, padding: 14, marginBottom: 20 },
  avisoTexto: { flex: 1, color: Colors.textPrimary, fontSize: 14, lineHeight: 20 },
  label: { fontSize: 14, fontWeight: '600', color: Colors.textPrimary, marginTop: 12, marginBottom: 6 },
  input: { borderWidth: 1, borderColor: Colors.border, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontSize: 16, color: Colors.textPrimary, backgroundColor: Colors.surface },
  boton: { marginTop: 28, backgroundColor: Colors.danger, borderRadius: 10, paddingVertical: 14, alignItems: 'center' },
  botonInactivo: { opacity: 0.4 },
  botonTexto: { color: '#fff', fontSize: 16, fontWeight: '700' },
});
