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
  // Sesion estilo apps bancarias (pedido del desarrollador, revirtiendo el
  // cierre inmediato de una version anterior): salir de la app brevemente
  // (cambiar a otra app para elegir un archivo a importar, un dialogo de
  // permiso de microfono, apagar la pantalla un momento, etc.) NO debe
  // cerrar la sesion. Solo se cierra si la app estuvo en segundo plano (o
  // el proceso matado del todo) mas de UMBRAL_INACTIVIDAD_MS. Se llama
  // desde el listener de AppState en _layout.tsx.
  registrarSalidaASegundoPlano: () => Promise<void>;
  verificarSesionAlVolverAPrimerPlano: () => Promise<void>;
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

// Umbral tipo apps bancarias: cuanto puede estar la app en segundo plano (o
// el proceso matado del todo) antes de pedir usuario/contrasena de nuevo.
// Una interrupcion corta (elegir un archivo Excel para importar clientes,
// el dialogo de permiso de microfono para grabar un fiado por voz, apagar
// la pantalla un momento) NO debe cerrar la sesion - solo una ausencia
// larga de verdad.
const UMBRAL_INACTIVIDAD_MS = 5 * 60 * 1000; // 5 minutos

const CLAVE_MARCA_SEGUNDO_PLANO = 'ultima_salida_segundo_plano';

// Guarda la marca de tiempo al salir a segundo plano. Se guarda en
// SecureStore (no en memoria/Zustand) porque tiene que sobrevivir a que el
// proceso se mate del todo (deslizar la app para cerrarla) - Zustand se
// reinicia de cero en ese caso, SecureStore no.
async function _marcarSalidaASegundoPlano(): Promise<void> {
  try {
    await SecureStore.setItemAsync(CLAVE_MARCA_SEGUNDO_PLANO, String(Date.now()));
  } catch {
    // Si falla el guardado, en el peor caso se trata la vuelta como "dentro
    // del umbral" (no hay marca = no se cierra sesion) - preferible a cerrar
    // sesion de mas por un fallo de escritura que nada tiene que ver con la
    // validez del token.
  }
}

// true si paso mas de UMBRAL_INACTIVIDAD_MS desde la ultima vez que la app
// salio a segundo plano. Si no hay marca guardada (primera apertura, o ya se
// limpio), se considera que NO excedio el umbral.
async function _tiempoInactivoExcedeUmbral(): Promise<boolean> {
  try {
    const marca = await SecureStore.getItemAsync(CLAVE_MARCA_SEGUNDO_PLANO);
    if (!marca) return false;
    const desde = parseInt(marca, 10);
    if (isNaN(desde)) return false;
    return (Date.now() - desde) > UMBRAL_INACTIVIDAD_MS;
  } catch {
    return false;
  }
}

async function _limpiarMarcaSegundoPlano(): Promise<void> {
  try {
    await SecureStore.deleteItemAsync(CLAVE_MARCA_SEGUNDO_PLANO);
  } catch {
    // No pasa nada si no se pudo borrar - la proxima vez que se lea, si la
    // marca quedo vieja, ya va a exceder el umbral igual (o ya fue
    // sobreescrita por la siguiente salida a segundo plano).
  }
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
    // una excepcion al reabrir la app desde segundo plano (el sistema pudo
    // haber invalidado la clave de cifrado mientras el proceso estaba
    // pausado/matado). Sin este try/catch, esa excepcion se escapaba de
    // loadToken() ANTES de llegar a poner loadingInicial en false - la app
    // se quedaba en la pantalla de carga para siempre, sin ningun error
    // visible en ningun lado (ni Soporte, ni el backend, porque ni
    // siquiera llegaba a hacer una peticion). Esto explica el bug de
    // "se queda cargando al reabrir la app tras solo minimizarla".
    //
    // El try/catch solo protege contra una excepcion - no contra una
    // promesa que nunca se resuelve ni se rechaza. Y eso es justo lo que
    // puede pasar: cuando el usuario DESLIZA la app para cerrarla (matando
    // el proceso de verdad, no solo mandarla a segundo plano) y la reabre
    // enseguida, el Keystore de Android a veces no esta listo todavia y
    // getItemAsync se queda colgado sin nunca resolver. Por eso esta
    // lectura tambien necesita el mismo timeout que usa el resto del
    // archivo (conLimiteDeTiempo) - si no responde en unos segundos, se
    // trata como si no hubiera token y se suelta loadingInicial, en vez de
    // dejar al usuario mirando la pantalla de carga para siempre.
    let token: string | null = null;
    try {
      token = await conLimiteDeTiempo(
        SecureStore.getItemAsync('access_token'), 8000, 'Tiempo de espera agotado leyendo la sesion guardada'
      );
    } catch (error: any) {
      errorLogger.log(error, 'Auth/loadToken:SecureStore-fallo');
      set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
      return;
    }

    if (!token) {
      set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
      return;
    }

    // Cubre el caso de que el proceso haya sido matado del todo (deslizar la
    // app para cerrarla) mientras estuvo mas de UMBRAL_INACTIVIDAD_MS fuera
    // de primer plano - acá no hay un listener de AppState corriendo
    // todavia (recien se esta creando el JS), asi que este chequeo tiene que
    // vivir en loadToken() tambien, no solo en verificarSesionAlVolverAPrimerPlano.
    const inactivoDemasiado = await _tiempoInactivoExcedeUmbral();
    await _limpiarMarcaSegundoPlano();
    if (inactivoDemasiado) {
      try { await SecureStore.deleteItemAsync('access_token'); } catch { /* ver comentario de arriba */ }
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

  registrarSalidaASegundoPlano: async () => {
    const { token } = get();
    if (!token) return;
    await _marcarSalidaASegundoPlano();
    // Se corta el WebSocket de tiempo real mientras esta en segundo plano -
    // Android igual restringe/mata conexiones de red en background, asi que
    // no vale la pena mantenerla viva. Se reconecta sola en
    // verificarSesionAlVolverAPrimerPlano si la sesion sigue activa.
    desconectarRealtime();
  },

  verificarSesionAlVolverAPrimerPlano: async () => {
    const { token } = get();
    if (!token) { await _limpiarMarcaSegundoPlano(); return; }

    const excedioElUmbral = await _tiempoInactivoExcedeUmbral();
    await _limpiarMarcaSegundoPlano();

    if (!excedioElUmbral) {
      // Dentro del umbral (ej. solo fue a elegir un archivo o a conceder un
      // permiso) - la sesion se mantiene, igual que en una app bancaria.
      conectarRealtime(token);
      return;
    }

    // Paso mas de UMBRAL_INACTIVIDAD_MS en segundo plano (o el proceso fue
    // matado y reabierto despues de ese tiempo) - por seguridad se pide
    // iniciar sesion de nuevo, sin importar si el token seguia siendo
    // valido en el backend.
    try {
      await SecureStore.deleteItemAsync('access_token');
    } catch (error) {
      // Si falla el borrado, igual limpiamos el estado en memoria - lo
      // peor que puede pasar es que el token quede huerfano en el
      // Keystore, pero la app ya no lo va a usar (AuthGuard redirige a
      // login apenas `token` pasa a null).
      errorLogger.log(error, 'Auth/verificarSesionAlVolverAPrimerPlano:SecureStore');
    }
    set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loading: false });
  },

  recargarPersonalizacion: async () => {
    const personalizacion = await _cargarPersonalizacion();
    set({ personalizacion });
  },
}));
