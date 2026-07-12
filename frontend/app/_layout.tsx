import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import { Stack, useRouter, useSegments } from 'expo-router';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import Toast from 'react-native-toast-message';
import { useAuthStore } from '../src/store/authStore';
import { errorLogger } from '../src/services/errorLogger';
import { LoadingScreen } from '../src/components/common/LoadingScreen';
import { BannerActualizacion } from '../src/components/common/BannerActualizacion';

// Capturar errores JS no manejados globalmente
const handler = (global as any).ErrorUtils?.getGlobalHandler?.();
if (handler) {
  (global as any).ErrorUtils.setGlobalHandler((error: Error, isFatal?: boolean) => {
    errorLogger.log(error, isFatal ? 'ERROR_FATAL' : 'ERROR_JS');
    handler(error, isFatal);
  });
}

function AuthGuard() {
  const { token, loading } = useAuthStore();
  const segments = useSegments();
  const router = useRouter();

  useEffect(() => {
    if (loading) return;

    // Rutas públicas: accesibles sin token
    const publicRoutes = ['login', 'register', 'recuperar-password'];
    const inPublicRoute = publicRoutes.includes(segments[0] as string);

    if (token && inPublicRoute) {
      router.replace('/(tabs)');
    } else if (!token && !inPublicRoute) {
      router.replace('/login');
    }
  }, [token, loading, segments]);

  return null;
}

export default function RootLayout() {
  const { loadToken, loading } = useAuthStore();

  useEffect(() => {
    loadToken();
  }, []);

  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SafeAreaProvider>
        <AuthGuard />
        <Stack screenOptions={{ headerShown: false }}>
          <Stack.Screen name="login" />
          <Stack.Screen name="register" />
          <Stack.Screen name="recuperar-password" />
          <Stack.Screen name="(tabs)" />
          <Stack.Screen name="suscripcion" />
          <Stack.Screen name="clientes/nuevo" />
          <Stack.Screen name="clientes/[id]/index" />
          <Stack.Screen name="clientes/[id]/movimiento" />
          <Stack.Screen name="proveedores/nuevo" />
          <Stack.Screen name="proveedores/[id]/index" />
          <Stack.Screen name="proveedores/[id]/movimiento" />
          <Stack.Screen name="soporte" />
          <Stack.Screen name="acerca" />
          <Stack.Screen name="sistema" />
        </Stack>

        {/* Se muestra encima mientras se valida la sesión guardada — evita
            el hueco en blanco que había antes de decidir a dónde navegar. */}
        {loading && (
          <View style={StyleSheet.absoluteFill}>
            <LoadingScreen />
          </View>
        )}

        <BannerActualizacion />
        <Toast />
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}
