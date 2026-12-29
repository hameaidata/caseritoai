import { useEffect, useRef } from 'react';
import { AppState, StyleSheet, View } from 'react-native';
import { Stack, useRouter, useSegments } from 'expo-router';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import { Colors } from '../src/theme';
import Toast from 'react-native-toast-message';
import { toastConfig, instalarToastLegible } from '../src/utils/toastConfig';
import { useAuthStore } from '../src/store/authStore';
import { errorLogger } from '../src/services/errorLogger';
import { recrearActividadNativa } from '../src/services/nativeRecreate';
import { LoadingScreen } from '../src/components/common/LoadingScreen';
import { BannerActualizacion } from '../src/components/common/BannerActualizacion';
import { AlertaAdminListener } from '../src/components/common/AlertaAdminListener';
import { AlertaPagoListener } from '../src/components/common/AlertaPagoListener';

// Umbral para forzar la reconstruccion nativa de la Activity al volver de
// segundo plano (ver RecreateActivityModule.kt / nativeRecreate.ts para el
// motivo completo: cuelgue confirmado con volcados de hilos reales donde
// la Activity queda "resumed" pero nunca dibuja el primer frame). Mismo
// valor que UMBRAL_REVALIDACION_BACKGROUND_MS en authStore.ts - no hay
// datos suficientes todavia para saber si conviene un umbral distinto, se
// deja igual por simplicidad hasta tener mas evidencia real de uso.
const UMBRAL_RECREATE_BACKGROUND_MS = 5 * 60 * 1000; // 5 minutos

// Marca de diagnostico temporal (ver investigacion del cuelgue al reabrir
// tras descartar muchas apps de recientes): confirma, via el bugreport de
// Android, que el proceso arranco pero el puente nativo tardo mas de 100s
// en llamar codigo JS (ni siquiera esta linea se ejecutaba). Esta marca
// corre apenas se evalua el bundle - si en Soporte aparece mucho despues
// de la hora en que se toco el icono, confirma que el cuello de botella
// esta en la inicializacion nativa (bridge/modulos), no en loadToken().
errorLogger.log('bundle evaluado', 'DIAG/arranque');
instalarToastLegible();   // [v2.2] avisos completos y del tamaño de la pantalla

// Capturar errores JS no manejados globalmente
const handler = (global as any).ErrorUtils?.getGlobalHandler?.();
if (handler) {
  (global as any).ErrorUtils.setGlobalHandler((error: Error, isFatal?: boolean) => {
    errorLogger.log(error, isFatal ? 'ERROR_FATAL' : 'ERROR_JS');
    handler(error, isFatal);
  });
}

function AuthGuard() {
  const { token, loadingInicial, usuario, suscripcionEstado } = useAuthStore();
  const segments = useSegments();
  const router = useRouter();

  useEffect(() => {
    if (loadingInicial) return;

    // Rutas públicas: accesibles sin token
    const publicRoutes = ['login', 'register', 'recuperar-password'];
    const inPublicRoute = publicRoutes.includes(segments[0] as string);

    // Pedido explícito del usuario: si el plan del negocio está VENCIDA o
    // CANCELADA, el login sigue funcionando (ver auth.py backend, ya no
    // bloquea ahí), pero NINGUNA otra pantalla debe ser alcanzable — solo
    // la de suscripción, para que el único camino posible sea renovar.
    // El desarrollador (es_superadmin) nunca queda atrapado acá, mismo
    // criterio que el backend en bloquear_si_suscripcion_vencida.
    const planVencido =
      !usuario?.es_superadmin &&
      (suscripcionEstado === 'VENCIDA' || suscripcionEstado === 'CANCELADA');

    // [v2.1] Negocios registrados antes de que el RUC/RUT/NIT fuera obligatorio
    // (o con uno mal escrito): el administrador debe completarlo antes de seguir,
    // incluso antes de la pantalla de suscripción. El backend ya devuelve la
    // lista vacía para el superadmin; los empleados no quedan frenados.
    const faltanDatos =
      !!usuario?.es_admin && !usuario?.es_superadmin && (usuario?.datos_pendientes?.length ?? 0) > 0;

    if (token && inPublicRoute) {
      router.replace(faltanDatos ? '/completar-datos' : planVencido ? '/suscripcion' : '/(tabs)');
    } else if (!token && !inPublicRoute) {
      router.replace('/login');
    } else if (token && faltanDatos && segments[0] !== 'completar-datos') {
      router.replace('/completar-datos');
    } else if (token && !faltanDatos && segments[0] === 'completar-datos') {
      router.replace(planVencido ? '/suscripcion' : '/(tabs)');
    } else if (token && !faltanDatos && planVencido && segments[0] !== 'suscripcion') {
      router.replace('/suscripcion');
    }
  }, [token, loadingInicial, usuario, suscripcionEstado, segments]);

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

  // Timestamp de cuando la app paso a background, para decidir si conviene
  // forzar recrearActividadNativa() al volver (ver constante de arriba).
  // Separado del tracking interno de authStore (_ultimoBackgroundEn) a
  // proposito: son dos preocupaciones distintas (sesion vs. capa nativa),
  // aunque hoy compartan el mismo umbral de 5 minutos.
  const ultimoBackgroundNativoEn = useRef<number | null>(null);

  useEffect(() => {
    // El token dura mientras exista actividad (ver comentario largo en
    // authStore.ts): salir a segundo plano NUNCA cierra la sesion, sin
    // importar el tiempo ni el motivo (elegir un archivo Excel, conceder el
    // permiso de contactos/microfono al importar un cliente o grabar un
    // fiado por voz, apagar la pantalla, etc). La unica sesion vive en el
    // token de SecureStore, que se invalida solo con logout() manual o un
    // 401 real del backend. Esto pausa/reanuda el WebSocket de tiempo real
    // al salir/volver de segundo plano, y ademas fuerza la reconstruccion
    // nativa de la Activity si estuvo un buen rato afuera (ver comentario
    // de UMBRAL_RECREATE_BACKGROUND_MS arriba).
    const subscripcion = AppState.addEventListener('change', (siguienteEstado) => {
      if (siguienteEstado === 'background') {
        ultimoBackgroundNativoEn.current = Date.now();
        pausarRealtimeEnSegundoPlano();
      } else if (siguienteEstado === 'active') {
        const desde = ultimoBackgroundNativoEn.current;
        ultimoBackgroundNativoEn.current = null;
        if (desde != null && Date.now() - desde >= UMBRAL_RECREATE_BACKGROUND_MS) {
          errorLogger.log('recreate() nativo disparado al volver de background prolongado', 'DIAG/recreate');
          recrearActividadNativa();
          // No llamamos a reanudarRealtimeAlVolverAPrimerPlano() aca: la
          // Activity se va a reconstruir, y _layout.tsx (con su useEffect
          // de loadToken) va a volver a montar desde cero solo.
          return;
        }
        reanudarRealtimeAlVolverAPrimerPlano();
      }
    });
    return () => subscripcion.remove();
  }, [pausarRealtimeEnSegundoPlano, reanudarRealtimeAlVolverAPrimerPlano]);

  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SafeAreaProvider>
        <AuthGuard />
        {/* [v2.3] Android dibuja de borde a borde (SDK 54): los botones del celular o la
            barra de gestos tapaban el menú de abajo y los botones finales de cada pantalla.
            Este SafeAreaView deja libre solo la franja que tapa esa barra (0 si no hay). */}
        <SafeAreaView style={{ flex: 1, backgroundColor: Colors.white }} edges={['bottom']}>
        <Stack screenOptions={{ headerShown: false }}>
          <Stack.Screen name="login" />
          <Stack.Screen name="register" />
          <Stack.Screen name="recuperar-password" />
          <Stack.Screen name="(tabs)" />
          <Stack.Screen name="suscripcion" />
          <Stack.Screen name="completar-datos" options={{ gestureEnabled: false }} />
          <Stack.Screen name="clientes/nuevo" />
          <Stack.Screen name="clientes/[id]/index" />
          <Stack.Screen name="clientes/[id]/movimiento" />
          <Stack.Screen name="proveedores/nuevo" />
          <Stack.Screen name="proveedores/[id]/index" />
          <Stack.Screen name="proveedores/[id]/movimiento" />
          <Stack.Screen name="compras/nueva" />
          <Stack.Screen name="compras/[id]" />
          <Stack.Screen name="compras/pago" />
          <Stack.Screen name="compras/importar" />
          <Stack.Screen name="cuentas-por-pagar" />
          <Stack.Screen name="precios-pendientes" />
          <Stack.Screen name="compras/sin-productos" />
          <Stack.Screen name="soporte" />
          <Stack.Screen name="acerca" />
          <Stack.Screen name="eliminar-cuenta" />
          <Stack.Screen name="sistema" />
          <Stack.Screen name="planes-admin" />
          <Stack.Screen name="negocios" />
          <Stack.Screen name="reportes-contables" />
        </Stack>
        </SafeAreaView>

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
        <Toast config={toastConfig} />
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}
