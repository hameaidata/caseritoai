import { useEffect } from 'react';
import { AppState, StyleSheet, View } from 'react-native';
import { Stack, useRouter, useSegments } from 'expo-router';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import Toast from 'react-native-toast-message';
import { useAuthStore } from '../src/store/authStore';
import { errorLogger } from '../src/services/errorLogger';
import { LoadingScreen } from '../src/components/common/LoadingScreen';
import { BannerActualizacion } from '../src/components/common/BannerActualizacion';
import { AlertaAdminListener } from '../src/components/common/AlertaAdminListener';
import { AlertaPagoListener } from '../src/components/common/AlertaPagoListener';

// Marca de diagnostico temporal (ver investigacion del cuelgue al reabrir
// tras descartar muchas apps de recientes): confirma, via el bugreport de
// Android, que el proceso arranco pero el puente nativo tardo mas de 100s
// en llamar codigo JS (ni siquiera esta linea se ejecutaba). Esta marca
// corre apenas se evalua el bundle - si en Soporte aparece mucho despues
// de la hora en que se toco el icono, confirma que el cuello de botella
// esta en la inicializacion nativa (bridge/modulos), no en loadToken().
errorLogger.log('bundle evaluado', 'DIAG/arranque');

// Capturar errores JS no manejados globalmente
const handler = (global as any).ErrorUtils?.getGlobalHandler?.();
if (handler) {
  (global as any).ErrorUtils.setGlobalHandler((error: Error, isFatal?: boolean) => {
    errorLogger.log(error, isFatal ? 'ERROR_FATAL' : 'ERROR_JS');
    handler(error, isFatal);
  });
}

function AuthGuard() {
  const { token, loadingInicial } = useAuthStore();
  const segments = useSegments();
  const router = useRouter();

  useEffect(() => {
    if (loadingInicial) return;

    // Rutas públicas: accesibles sin token
    const publicRoutes = ['login', 'register', 'recuperar-password'];
    const inPublicRoute = publicRoutes.includes(segments[0] as string);

    if (token && inPublicRoute) {
      router.replace('/(tabs)');
    } else if (!token && !inPublicRoute) {
      router.replace('/login');
    }
  }, [token, loadingInicial, segments]);

  return null;
}

export default function RootLayout() {
  const {
    loadToken,
    loadingInicial,
    pausarRealtimeEnSegundoPlano,
    reanudarRealtimeAlVolverAPrimerPlano,
  } = useAuthStore();

  useEffect(() => {
    loadToken();
  }, []);

  useEffect(() => {
    // El token dura mientras exista actividad (ver comentario largo en
    // authStore.ts): salir a segundo plano NUNCA cierra la sesion, sin
    // importar el tiempo ni el motivo (elegir un archivo Excel, conceder el
    // permiso de contactos/microfono al importar un cliente o grabar un
    // fiado por voz, apagar la pantalla, etc). La unica sesion vive en el
    // token de SecureStore, que se invalida solo con logout() manual o un
    // 401 real del backend. Esto solo pausa/reanuda el WebSocket de tiempo
    // real al salir/volver de segundo plano.
    const subscripcion = AppState.addEventListener('change', (siguienteEstado) => {
      if (siguienteEstado === 'background') {
        pausarRealtimeEnSegundoPlano();
      } else if (siguienteEstado === 'active') {
        reanudarRealtimeAlVolverAPrimerPlano();
      }
    });
    return () => subscripcion.remove();
  }, [pausarRealtimeEnSegundoPlano, reanudarRealtimeAlVolverAPrimerPlano]);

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
          <Stack.Screen name="negocios" />
        </Stack>

        {/* Se muestra encima SOLO mientras se valida la sesion guardada al
            abrir la app (loadingInicial) - evita el hueco en blanco que
            habia antes de decidir a donde navegar. Deliberadamente NO usa
            el `loading` del boton de Ingresar/Registrar: antes compartian
            el mismo booleano, asi que presionar "Ingresar" tapaba el
            formulario entero con esta pantalla completa mientras el
            backend respondia (peor aun si Neon estaba "dormido" - parecia
            que la app se habia colgado). */}
        {loadingInicial && (
          <View style={StyleSheet.absoluteFill}>
            <LoadingScreen />
          </View>
        )}

        <BannerActualizacion />
        <AlertaAdminListener />
        <AlertaPagoListener />
        <Toast />
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}
