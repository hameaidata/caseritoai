import { create } from 'zustand';
import * as SecureStore from 'expo-secure-store';
import { authApi, negocioApi } from '../services/api';
import { conectarRealtime, desconectarRealtime } from '../services/realtime';
import { errorLogger } from '../services/errorLogger';

export interface Personalizacion {
  color_primario: string | null;
  color_secundario: string | null;
  logo_base64: string | null;
  // QR de cobro rapido para ventas (configurado por el admin)
  yape_qr_base64: string | null;
  plin_qr_base64: string | null;
}

interface AuthState {
  token: string | null;
  usuario: {
    id: string;
    nombre: string;
    email: string;
    negocio_id: string;
    nombre_negocio: string;
    es_admin: boolean;
    // Distinto de es_admin: es_admin es "administrador de SU negocio".
    // es_superadmin es exclusivo del dueno de la plataforma (Hamer) - solo
    // asi se muestra la pantalla de configuracion del sistema.
    es_superadmin: boolean;
  } | null;
  personalizacion: Personalizacion;
  // Solo para la validacion de sesion al ABRIR la app (loadToken) - controla
  // la pantalla de carga a pantalla completa en _layout.tsx y el gate de
  // navegacion de AuthGuard. Deliberadamente separado de `loading` de abajo:
  // antes ambos usaban el mismo booleano, asi que al presionar "Ingresar" en
  // LoginScreen, la pantalla de carga A PANTALLA COMPLETA de _layout.tsx
  // tapaba el formulario entero - si el backend tardaba en despertar (Neon
  // dormido), parecia que la app se habia "colgado" en vez de solo mostrar
  // el boton girando.
  loadingInicial: boolean;
  // Spinner del boton de Ingresar/Registrar - NO afecta la pantalla de carga
  // ni la navegacion.
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (negocio: { nombre: string; celular: string }, usuario: { nombre: string; email: string; password: string }) => Promise<void>;
  logout: () => Promise<void>;
  loadToken: () => Promise<void>;
  recargarPersonalizacion: () => Promise<void>;
  // Limpia SOLO el estado en memoria (Zustand), sin llamar al backend ni
  // tocar SecureStore - lo usa el interceptor de api.ts cuando cualquier
  // request responde 401, para que la app se entere en el momento de que
  // la sesion ya no es valida y navegue a login. Antes, el interceptor
  // borraba el token de SecureStore pero el estado en memoria seguia
  // creyendo que habia sesion activa - la app quedaba "viva" pero rota
  // (pantallas en blanco / errores repetidos) hasta que el usuario
  // borraba cache o reinstalaba, que era la unica forma de forzar una
  // relectura de SecureStore (ya vacio) y recien ahi volver al login.
  cerrarSesionLocal: () => void;
  // El token dura mientras exista actividad: NO se cierra sesion por salir
  // a segundo plano, sin importar el tiempo (ver historial: primero se
  // cerraba sesion al instante al salir de la app - commit 6130ba4 -, luego
  // se probo un umbral de 5 minutos - commit 4797ed9 -, y en ambos casos
  // interrumpia flujos reales: elegir un archivo Excel, el dialogo de
  // permiso de microfono/contactos, etc. seguian mandando al usuario de
  // vuelta al login). Ahora la UNICA fuente de verdad es el token guardado
  // en SecureStore: dura hasta que el usuario cierra sesion a mano, o hasta
  // que el backend lo rechaza con 401 (token invalido/vencido - dura 7 dias
  // desde el login, ver ACCESS_TOKEN_EXPIRE_MINUTES en el backend). Estas
  // dos funciones solo se encargan de pausar/reanudar el WebSocket de
  // tiempo real al salir/volver de segundo plano - no tocan el token.
  pausarRealtimeEnSegundoPlano: () => void;
  reanudarRealtimeAlVolverAPrimerPlano: () => void;
}

const PERSONALIZACION_DEFAULT: Personalizacion = {
  color_primario: null,
  color_secundario: null,
  logo_base64: null,
  yape_qr_base64: null,
  plin_qr_base64: null,
};

async function _cargarPersonalizacion(): Promise<Personalizacion> {
  try {
    const res = await negocioApi.personalizacion();
    return {
      color_primario: res.data.color_primario || null,
      color_secundario: res.data.color_secundario || null,
      logo_base64: res.data.logo_base64 || null,
      // Antes no se copiaban estos dos campos aunque el backend si los manda:
      // el QR de cobro nunca se mostraba en ningun modulo (ventas ni fiados).
      yape_qr_base64: res.data.yape_qr_base64 || null,
      plin_qr_base64: res.data.plin_qr_base64 || null,
    };
  } catch {
    return PERSONALIZACION_DEFAULT;
  }
}

// Salvavidas ante el caso (documentado en el ecosistema de axios + React
// Native) donde el timeout configurado en la instancia de axios (api.ts,
// 15000ms) no siempre se dispara en Android si la conexion queda a medias
// (no rechaza, tampoco responde) - sin esto, una peticion asi deja la
// promesa colgada para siempre y con ella el spinner de "Ingresar".
// Con esto, aunque axios se quede callado, esta carrera igual rechaza a los
// `ms` milisegundos y el catch de arriba puede mostrar un error y soltar
// el boton.
function conLimiteDeTiempo<T>(promesa: Promise<T>, ms: number, mensaje: string): Promise<T> {
  return Promise.race([
    promesa,
    new Promise<T>((_, reject) => setTimeout(() => reject(new Error(mensaje)), ms)),
  ]);
}

type SesionCargada = { usuario: AuthState['usuario']; personalizacion: Personalizacion };

async function _intentarCargarSesion(): Promise<SesionCargada> {
  // En paralelo, no en secuencia - antes cada apertura de la app esperaba
  // primero /auth/me y RECIEN DESPUES pedia la personalizacion, sumando los
  // dos tiempos de respuesta. Con el backend en Lambda + Neon (que se
  // duerme cuando no hay uso - ver README_DEPLOY.md), un solo "cold start"
  // ya se siente lento; dos en fila lo hacia peor.
  const [res, personalizacion] = await Promise.all([
    authApi.me(),
    _cargarPersonalizacion(),
  ]);
  return {
    usuario: {
      id: res.data.usuario_id,
      nombre: res.data.nombre,
      email: res.data.email,
      negocio_id: res.data.negocio_id,
      nombre_negocio: res.data.nombre_negocio,
      es_admin: res.data.es_admin,
      es_superadmin: res.data.es_superadmin,
    },
    personalizacion,
  };
}

export const useAuthStore = create<AuthState>((set, get) => ({
  token: null,
  usuario: null,
  personalizacion: PERSONALIZACION_DEFAULT,
  loadingInicial: true,
  loading: false,

  loadToken: async () => {
    set({ loadingInicial: true });

    // CRITICO: esta lectura NO puede quedar sin proteger. En Android, el
    // almacenamiento cifrado que usa SecureStore (Keystore) a veces lanza
    // una excepcion o se queda colgada sin resolver justo al recrear el
    // proceso desde cero (el sistema mato la app en segundo plano para
    // liberar memoria - esto es normal y le pasa a CUALQUIER app, no solo
    // a esta - y el Keystore tarda un poco en estar listo otra vez apenas
    // arranca el proceso).
    //
    // ANTES: un solo intento con timeout de 8s, y si fallaba (excepcion O
    // timeout) se asumia "no hay sesion" y se mandaba al usuario a escribir
    // su email/contraseña de nuevo - aunque el token siguiera intacto en el
    // disco. En un celular de gama baja (el caso tipico de un bodeguero),
    // bajo presion de memoria justo al reabrir la app, 8s a veces no
    // alcanzaba para que el Keystore respondiera, y el usuario terminaba
    // "cerrando sesion" el solo con volver de otra app - exactamente el
    // reporte de que la app "no tiene persistencia como las apps de
    // bancos". Ahora se reintenta antes de rendirse: solo se manda al login
    // si DE VERDAD no hay token guardado (lectura exitosa que devuelve
    // null/vacio), nunca solo porque la lectura fue lenta una vez.
    let token: string | null = null;
    let lecturaOk = false;
    for (let intentoLectura = 1; intentoLectura <= 3 && !lecturaOk; intentoLectura++) {
      try {
        token = await conLimiteDeTiempo(
          SecureStore.getItemAsync('access_token'),
          12000,
          'Tiempo de espera agotado leyendo la sesion guardada'
        );
        lecturaOk = true;
      } catch (error: any) {
        errorLogger.log(error, `Auth/loadToken:SecureStore-fallo-intento-${intentoLectura}`);
        if (intentoLectura === 3) {
          // Recien aca, tras 3 intentos (Keystore realmente no responde),
          // se suelta loadingInicial para no dejar al usuario atascado
          // mirando la pantalla de carga para siempre. No se borra nada
          // de SecureStore - el token real puede seguir intacto - pero sin
          // poder leerlo no hay forma de continuar sin pedir login.
          set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
          return;
        }
        // Pequeña pausa antes de reintentar - le da tiempo al Keystore de
        // terminar de inicializarse tras el arranque en frio del proceso.
        await new Promise((r) => setTimeout(r, 800));
      }
    }

    if (!token) {
      // Lectura exitosa y realmente no hay token guardado (nunca inicio
      // sesion, o cerro sesion manualmente antes) - aca si corresponde
      // mostrar el login.
      set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
      return;
    }

    // Hasta 2 intentos antes de rendirse. Importante: un timeout o error de
    // red (ej. "cold start" de Lambda/Neon tras un rato sin uso - se
    // duermen para no cobrar de mas, ver README_DEPLOY.md) NO es lo mismo
    // que un token invalido. Antes, cualquier error aca borraba la sesion y
    // mandaba al usuario de vuelta al login - aunque su token siguiera
    // siendo valido y el problema fuera solo que el backend tardo en
    // despertar. Ahora solo se cierra sesion ante un 401 real.
    for (let intento = 1; intento <= 2; intento++) {
      try {
        const { usuario, personalizacion } = await conLimiteDeTiempo(
          _intentarCargarSesion(), 20000, 'Tiempo de espera agotado validando la sesion'
        );
        set({ token, usuario, personalizacion, loadingInicial: false });
        conectarRealtime(token);
        return;
      } catch (error: any) {
        if (error?.response?.status === 401) {
          errorLogger.log(error, 'Auth/loadToken:401-token-invalido');
          await SecureStore.deleteItemAsync('access_token');
          set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
          return;
        }
        if (intento === 2) {
          // Seguimos sin poder validar contra el backend (red caida, o
          // Lambda/Neon tardando demasiado). No borramos el token - sigue
          // siendo valido hasta que el backend diga lo contrario - pero
          // soltamos loadingInicial para no dejar al usuario atascado
          // mirando la pantalla de carga para siempre.
          errorLogger.log(error, 'Auth/loadToken:reintentos-agotados');
          set({ token, loadingInicial: false });
        }
      }
    }
  },

  login: async (email, password) => {
    set({ loading: true });
    try {
      const res = await conLimiteDeTiempo(
        authApi.login(email, password), 20000, 'El servidor esta tardando en responder. Intenta de nuevo en unos segundos.'
      );
      const { access_token, nombre_negocio, negocio_id, usuario_id, es_admin } = res.data;
      await SecureStore.setItemAsync('access_token', access_token);
      const me = await conLimiteDeTiempo(authApi.me(), 20000, 'El servidor esta tardando en responder. Intenta de nuevo en unos segundos.');
      const personalizacion = await _cargarPersonalizacion();
      set({
        token: access_token,
        usuario: {
          id: usuario_id,
          nombre: me.data.nombre,
          email: me.data.email,
          negocio_id,
          nombre_negocio,
          es_admin,
          es_superadmin: me.data.es_superadmin,
        },
        personalizacion,
        loading: false,
      });
      conectarRealtime(access_token);
    } catch (e) {
      errorLogger.log(e, 'Auth/login');
      set({ loading: false });
      throw e;
    }
  },

  register: async (negocio, usuario) => {
    set({ loading: true });
    try {
      const res = await conLimiteDeTiempo(
        authApi.register({ negocio, usuario }), 20000, 'El servidor esta tardando en responder. Intenta de nuevo en unos segundos.'
      );
      const { access_token, nombre_negocio, negocio_id, usuario_id, es_admin } = res.data;
      await SecureStore.setItemAsync('access_token', access_token);
      set({
        token: access_token,
        usuario: {
          id: usuario_id,
          nombre: usuario.nombre,
          email: usuario.email,
          negocio_id,
          nombre_negocio,
          es_admin,
          // Un negocio recien registrado nunca es dueno de la plataforma.
          es_superadmin: false,
        },
        personalizacion: PERSONALIZACION_DEFAULT,
        loading: false,
      });
      conectarRealtime(access_token);
    } catch (e) {
      errorLogger.log(e, 'Auth/register');
      set({ loading: false });
      throw e;
    }
  },

  logout: async () => {
    // Cierra la sesion en el servidor (invalida este token en la DB)
    try { await authApi.logout(); } catch { /* si falla, igual limpiamos localmente */ }
    await SecureStore.deleteItemAsync('access_token');
    desconectarRealtime();
    set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT });
  },

  cerrarSesionLocal: () => {
    desconectarRealtime();
    set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loading: false });
  },

  pausarRealtimeEnSegundoPlano: () => {
    // Solo corta el WebSocket - Android igual restringe/mata conexiones de
    // red en background, asi que no vale la pena mantenerla viva. NO toca
    // el token ni la sesion (ver comentario en la interfaz de arriba).
    desconectarRealtime();
  },

  reanudarRealtimeAlVolverAPrimerPlano: () => {
    const { token } = get();
    if (token) conectarRealtime(token);
  },

  recargarPersonalizacion: async () => {
    const personalizacion = await _cargarPersonalizacion();
    set({ personalizacion });
  },
}));
