/**
 * [v2.1] Negocios registrados antes de que el RUC/RUT/NIT fuera obligatorio
 * (o con uno mal escrito). AuthGuard (_layout.tsx) trae aquí al administrador
 * del negocio y no lo deja salir hasta completarlo. Usa /auth/completar-datos,
 * que funciona aunque el plan esté vencido. Los empleados y el superadmin no
 * pasan por esta pantalla.
 */
import React, { useState } from 'react';
import { View, Text, StyleSheet, ScrollView, KeyboardAvoidingView, Platform } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { Input } from '../src/components/common/Input';
import { Button } from '../src/components/common/Button';
import { SelectorPais } from '../src/components/common/SelectorPais';
import { authApi } from '../src/services/api';
import { useAuthStore } from '../src/store/authStore';
import { mensajeErrorApi } from '../src/utils/mensajeErrorApi';
import { CodigoPais, PAISES, PAIS_POR_DEFECTO, errorRuc, etiquetaId, tipoRuc } from '../src/utils/ruc';
import { Colors, Typography, Spacing, Radius } from '../src/theme';

export default function CompletarDatosScreen() {
  const { usuario, marcarDatosCompletos, logout } = useAuthStore();
  const [pais, setPais] = useState<CodigoPais>(PAIS_POR_DEFECTO);
  const [ruc, setRuc] = useState('');
  const [error, setError] = useState<string | undefined>();
  const [guardando, setGuardando] = useState(false);
  const etiqueta = etiquetaId(pais);
  const tipo = tipoRuc(ruc, pais);

  const guardar = async () => {
    const e = errorRuc(ruc, pais);
    if (e) { setError(e); return; }
    setGuardando(true);
    try {
      await authApi.completarDatos({ pais, ruc });
      Toast.show({ type: 'success', text1: `${etiqueta} guardado`, text2: '¡Gracias! Ya puedes seguir usando CaseritoAI.' });
      marcarDatosCompletos(); // AuthGuard lleva al inicio (o a Suscripción si el plan venció)
    } catch (err: any) {
      setError(mensajeErrorApi(err, `No se pudo guardar el ${etiqueta}`));
    } finally {
      setGuardando(false);
    }
  };

  return (
    <SafeAreaView style={styles.container}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
          <View style={styles.icono}>
            <Ionicons name="document-text-outline" size={36} color={Colors.primary} />
          </View>
          <Text style={styles.titulo}>Actualiza los datos de tu negocio</Text>
          <Text style={styles.texto}>
            Ahora el número de identificación tributaria es obligatorio para todos los negocios de CaseritoAI.
            {usuario?.nombre_negocio ? ` Ingresa el de "${usuario.nombre_negocio}" para continuar.` : ' Ingrésalo para continuar.'}
            {' '}Solo se pide una vez.
          </Text>

          <Text style={styles.label}>País</Text>
          <SelectorPais valor={pais} onCambiar={(p) => { setPais(p); setError(undefined); }} />

          <Input
            label={tipo ? `${etiqueta} · ${tipo}` : `${etiqueta} del negocio`}
            placeholder={PAISES.find((p) => p.codigo === pais)?.ejemplo}
            leftIcon="document-text-outline"
            keyboardType={pais === 'CL' ? 'default' : 'number-pad'}
            autoCapitalize="characters"
            maxLength={20}
            value={ruc}
            onChangeText={(v) => { setRuc(v); setError(undefined); }}
            error={error}
          />

          <Button title={`Guardar ${etiqueta}`} onPress={guardar} loading={guardando} fullWidth />
          <Button title="Cerrar sesión" variant="ghost" onPress={logout} fullWidth style={{ marginTop: Spacing.sm }} />
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  scroll: { padding: Spacing.lg, paddingTop: Spacing.xl },
  icono: { alignSelf: 'center', width: 72, height: 72, borderRadius: Radius.full, backgroundColor: Colors.gray100,
           alignItems: 'center', justifyContent: 'center', marginBottom: Spacing.md },
  titulo: { fontSize: Typography.xl, fontWeight: '700', color: Colors.textPrimary, textAlign: 'center', marginBottom: Spacing.sm },
  texto: { fontSize: Typography.base, color: Colors.textSecondary, textAlign: 'center', marginBottom: Spacing.lg, lineHeight: 22 },
  label: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: Spacing.xs },
});
