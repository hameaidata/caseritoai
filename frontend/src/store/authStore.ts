import { create } from 'zustand';
import { tokenStorage } from '../services/tokenStorage';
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
    // [v2.1] Datos obligatorios que le faltan al negocio (hoy: ['ruc']). Si
    // el usuario es administrador, AuthGuard lo lleva a /completar-datos.
    datos_pendientes: string[];
  } | null;
  // Estado de la suscripción del negocio ("TRIAL" | "ACTIVA" | "VENCIDA" |
  // "CANCELADA"), separado de `usuario` porque puede cambiar SIN un login
  // nuevo (el trial vence en medio de una sesión ya abierta, o el usuario
  // paga desde la pantalla de suscripción) - ver actualizarSuscripcionEstado
  // y AuthGuard en _layout.tsx, que redirige y bloquea toda la navegación
  // fuera de /suscripcion mientras esto sea VENCIDA o CANCELADA (pedido
  // explícito del usuario: login siempre permitido, pero ninguna otra
  // funcionalidad hasta renovar). null solo antes del primer login/me.
  suscripcionEstado: string | null;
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
  // liberarDispositivo: solo admins, cuando el plan esta lleno (ver LoginScreen).
  login: (email: string, password: string, liberarDispositivo?: boolean) => Promise<void>;
  register: (negocio: { nombre: string; celular: string; ruc: string; pais?: string }, usuario: { nombre: string; email: string; password: string }) => Promise<void>;
  logout: () => Promise<void>;
  // Pedido explicito del usuario (no un default de Expo/React Native):
  // cada arranque de la app DESDE CERO - proceso nuevo, sea porque el
  // usuario cerro la app de recientes, el sistema mato el proceso en
  // segundo plano por memoria, se reinicio el celular, o
  // recrearActividadNativa() la reconstruyo tras 5+ min en background (ver
  // _layout.tsx) - exige volver a loguearse SIN EXCEPCION, aunque el token
  // guardado siga siendo tecnicamente valido (no vencido, no revocado).
  // Por eso loadToken() ya NO intenta leer ni validar el token guardado -
  // lo borra de una y listo. Esto es intencional y distinto de "cerrar
  // sesion por seguridad": es una decision de producto, no una reaccion a
  // un token invalido.
  //
  // Importante: esto NO afecta ninguna accion dentro de una sesion ya
  // abierta y en uso (permisos de microfono/contactos, selector de
  // archivos, ir a Culqi, grabar un fiado por voz, etc.) - ninguna de esas
  // reinicia el proceso ni vuelve a montar _layout.tsx, solo disparan
  // AppState background/active, manejado aparte por
  // pausarRealtimeEnSegundoPlano/reanudarRealtimeAlVolverAPrimerPlano sin
  // tocar la sesion (ver comentario mas abajo). loadToken() SOLO corre una
  // vez, en el montaje de _layout.tsx - exactamente en el momento de un
  // arranque nuevo de verdad, nunca en esos otros casos.
  loadToken: () => Promise<void>;
  recargarPersonalizacion: () => Promise<void>;
  // Reintenta /auth/me + personalizacion EN SEGUNDO PLANO, sin tocar
  // loadingInicial ni mostrar la pantalla de carga. Ya no debería disparar
  // nunca en la practica desde que loadToken() siempre exige login de cero
  // (token y usuario quedan sincronizados en todo momento) - se deja como
  // red de seguridad generica para DashboardScreen, sin costo si nunca se
  // usa (el guard `if (!token) return` la vuelve un no-op).
  recargarSesion: () => Promise<void>;
  // Limpia SOLO el estado en memoria (Zustand), sin llamar al backend ni
  // tocar el token guardado - lo usa el interceptor de api.ts cuando
  // cualquier request responde 401, para que la app se entere en el
  // momento de que la sesion ya no es valida y navegue a login. Antes, el
  // interceptor borraba el token guardado pero el estado en memoria seguia
  // creyendo que habia sesion activa - la app quedaba "viva" pero rota
  // (pantallas en blanco / errores repetidos) hasta que el usuario
  // borraba cache o reinstalaba, que era la unica forma de forzar una
  // relectura del token (ya vacio) y recien ahi volver al login.
  cerrarSesionLocal: () => void;
  // Escape manual para cuando loadToken() se queda pegado (ver comentario
  // largo arriba de loadToken): el usuario puede tocar un botón en la
  // pantalla de carga (LoadingScreen) para saltar directo al login sin
  // esperar a que venzan los timeouts internos. No borra el token
  // guardado - si el intento en curso de loadToken() termina llegando
  // tarde con una sesión válida, se ignora (ver `generacion` en la
  // implementación) para no pisar la pantalla de login a medio uso.
  escaparCargaInicial: () => void;
  // El token dura mientras exista actividad: NO se cierra sesion por salir
  // a segundo plano, sin importar el tiempo (ver historial: primero se
  // cerraba sesion al instante al salir de la app - commit 6130ba4 -, luego
  // se probo un umbral de 5 minutos - commit 4797ed9 -, y en ambos casos
  // interrumpia flujos reales: elegir un archivo Excel, el dialogo de
  // permiso de microfono/contactos, etc. seguian mandando al usuario de
  // vuelta al login). Ahora la UNICA fuente de verdad sigue siendo el token
  // guardado: dura hasta que el usuario cierra sesion a mano, o hasta que
  // el backend lo rechaza con 401 (token invalido/vencido - dura 7 dias
  // desde el login, ver ACCESS_TOKEN_EXPIRE_MINUTES en el backend).
  // pausarRealtimeEnSegundoPlano corta el WebSocket y anota la hora. Al
  // volver, reanudarRealtimeAlVolverAPrimerPlano decide segun cuanto tiempo
  // paso (ver _reanudarConRevalidacion): menos de 5 minutos, reconecta el
  // WebSocket de una; 5 minutos o mas, valida contra /auth/me PRIMERO y
  // recien despues reconecta - asi no se reabre un canal de tiempo real
  // para una sesion que ya no es valida. Un 401 en esa validacion cierra
  // sesion local sin reconectar nada; un error de red/timeout no cierra
  // sesion (se reconecta igual, el backend valida en la siguiente
  // operacion real).
  pausarRealtimeEnSegundoPlano: () => void;
  reanudarRealtimeAlVolverAPrimerPlano: () => void;
  // Actualiza SOLO el estado de suscripción en memoria, sin tocar token ni
  // usuario - la usa SuscripcionScreen justo después de un pago exitoso (o
  // de consultar /suscripcion/estado) para que AuthGuard se entere al
  // instante de que ya puede dejar navegar al resto de la app, sin esperar
  // a otro login ni a la próxima revalidación en background.
  actualizarSuscripcionEstado: (estado: string) => void;
  marcarDatosCompletos: () => void;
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

// Contador de "generacion" de loadToken(): cada llamada (o el escape manual
// del usuario desde LoadingScreen) incrementa esto y guarda su propio
// numero. Antes de aplicar CUALQUIER resultado (exito o fallo), el codigo
// de abajo revisa si su generacion sigue siendo la vigente - si no, se
// descarta en silencio. Esto evita que un intento viejo y lento (ej. el
// usuario ya tocó "ir al login" a mano, o se disparó un loadToken() nuevo)
// termine llegando tarde y pisando un estado mas nuevo.
let _generacionLoadToken = 0;

// Hora (Date.now()) en la que la app paso a segundo plano por ultima vez,
// o null si esta en primer plano / recien arranco. La usa
// _reanudarConRevalidacion para decidir si vale la pena llamar a /auth/me
// al volver.
let _ultimoBackgroundEn: number | null = null;

// Umbral a partir del cual, al volver de segundo plano, se revalida el
// token contra el backend antes de seguir confiando en el. Por debajo de
// esto no se llama a nada (evita trafico de red innecesario en el caso mas
// comun: el usuario cambia de app un momento y vuelve enseguida).
const UMBRAL_REVALIDACION_BACKGROUND_MS = 5 * 60 * 1000; // 5 minutos

// Se llama desde reanudarRealtimeAlVolverAPrimerPlano. Decide si reconectar
// el WebSocket de inmediato o validar primero contra /auth/me:
//   - Sin token, o sin registro de cuando paso a background: nada que
//     hacer.
//   - Menos del umbral en background: se asume que la sesion sigue viva,
//     reconecta de una (no vale la pena frenar la UX por un cambio de app
//     de unos segundos).
//   - Umbral o mas: valida ANTES de reabrir el canal de tiempo real. Un 200
//     reconecta con normalidad. Un 401 real cierra sesion local y NO
//     reconecta (ya no hay sesion que mantener viva). Cualquier otro error
//     (red caida, timeout, "cold start" de Lambda/Neon) no cierra sesion -
//     misma logica que loadToken() mas abajo - y reconecta igual, a modo de
//     mejor esfuerzo; el backend valida en la proxima operacion real.
async function _reanudarConRevalidacion(
  get: () => AuthState,
  set: (cambios: Partial<AuthState>) => void
): Promise<void> {
  const desde = _ultimoBackgroundEn;
  _ultimoBackgroundEn = null;

  const { token } = get();
  if (!token) return;

  if (desde == null || Date.now() - desde < UMBRAL_REVALIDACION_BACKGROUND_MS) {
    conectarRealtime(token);
    return;
  }

  try {
    const me = await conLimiteDeTiempo(authApi.me(), 8000, 'Tiempo de espera agotado revalidando la sesion');
    // Aprovecha esta revalidación (ya de por sí gatillada por volver de 5+
    // min en background) para refrescar tambien el estado de suscripción:
    // es el momento en que la app se entera de que el trial venció DURANTE
    // una sesión ya abierta, sin esperar a que el usuario cierre y vuelva a
    // abrir la app. AuthGuard reacciona solo a este cambio de estado.
    set({ suscripcionEstado: me.data.suscripcion_estado });
    conectarRealtime(token);
  } catch (error: any) {
    if (error?.response?.status === 401) {
      errorLogger.log(error, 'Auth/revalidarAlVolver:401-token-invalido');
      await tokenStorage.borrar();
      set({ token: null, usuario: null, suscripcionEstado: null, personalizacion: PERSONALIZACION_DEFAULT });
      return;
    }
    // Red caida / timeout / servidor lento: no se toca la sesion, pero
    // tampoco se sabe con certeza que sigue viva - se reconecta igual como
    // mejor esfuerzo.
    conectarRealtime(token);
  }
}

type SesionCargada = {
  usuario: AuthState['usuario'];
  personalizacion: Personalizacion;
  suscripcionEstado: string;
};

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
      datos_pendientes: res.data.datos_pendientes ?? [],
    },
    personalizacion,
    suscripcionEstado: res.data.suscripcion_estado,
  };
}

export const useAuthStore = create<AuthState>((set, get) => ({
  token: null,
  usuario: null,
  suscripcionEstado: null,
  personalizacion: PERSONALIZACION_DEFAULT,
  loadingInicial: true,
  loading: false,

  loadToken: async () => {
    _generacionLoadToken += 1;
    const miGeneracion = _generacionLoadToken;
    set({ loadingInicial: true });

    // Pedido explicito del usuario (ver comentario largo en la interfaz de
    // arriba, junto a la declaracion de loadToken): cada arranque de la app
    // desde cero exige login de nuevo, sin excepcion, sin intentar validar
    // el token guardado. Se borra directamente - best-effort, con timeout
    // corto por si AsyncStorage se queda "a medias" (mismo problema de
    // axios+RN documentado en conLimiteDeTiempo, aplicable tambien a
    // operaciones nativas puente-JS en general).
    errorLogger.log('arranque nuevo - se exige login de nuevo (borrando sesion guardada)', 'DIAG/loadToken');
    // [v2.1] Antes de borrar el token local, se cierra su sesion en el
    // servidor. Sin esto, cada apertura de la app dejaba una sesion huerfana
    // ocupando un cupo del plan de dispositivos (asi aparecia el mismo
    // celular 3 veces en Panel de administracion -> Dispositivos). Sin
    // esperar la respuesta: no debe retrasar el arranque.
    try {
      const tokenAnterior = await conLimiteDeTiempo(tokenStorage.obtener(), 3000, 'Tiempo de espera agotado leyendo la sesion guardada');
      if (tokenAnterior) {
        conLimiteDeTiempo(authApi.logout(tokenAnterior), 5000, 'Tiempo de espera agotado cerrando la sesion anterior')
          .catch((error) => errorLogger.log(error, 'Auth/loadToken:no-se-pudo-cerrar-sesion-anterior'));
      }
    } catch (error) {
      errorLogger.log(error, 'Auth/loadToken:no-se-pudo-leer-token');
    }
    try {
      await conLimiteDeTiempo(tokenStorage.borrar(), 5000, 'Tiempo de espera agotado borrando la sesion guardada');
    } catch (error) {
      errorLogger.log(error, 'Auth/loadToken:no-se-pudo-borrar-token');
    }

    // Aplica el resultado SOLO si nadie mas (un loadToken() mas nuevo, o el
    // escape manual de LoadingScreen) tomo la posta mientras tanto.
    if (miGeneracion === _generacionLoadToken) {
      set({ token: null, usuario: null, suscripcionEstado: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
    }
  },

  escaparCargaInicial: () => {
    // Invalida cualquier loadToken() en curso (ver _generacionLoadToken) y
    // libera la pantalla de carga de inmediato. No borra el token
    // guardado - si el usuario vuelve a abrir la app mas tarde y todo
    // responde normal, entra directo sin pedirle nada.
    _generacionLoadToken += 1;
    desconectarRealtime();
    set({ token: null, usuario: null, suscripcionEstado: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
  },

  login: async (email, password, liberarDispositivo = false) => {
    set({ loading: true });
    try {
      const res = await conLimiteDeTiempo(
        authApi.login(email, password, liberarDispositivo), 20000, 'El servidor esta tardando en responder. Intenta de nuevo en unos segundos.'
      );
      const { access_token, nombre_negocio, negocio_id, usuario_id, es_admin } = res.data;
      await tokenStorage.guardar(access_token);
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
          datos_pendientes: me.data.datos_pendientes ?? [],
        },
        // Login siempre se permite aunque el plan esté vencido (ver
        // auth.py backend) - acá solo se refleja el estado para que
        // AuthGuard redirija a /suscripcion y bloquee el resto si
        // corresponde, nunca para cortar el login en sí.
        suscripcionEstado: me.data.suscripcion_estado,
        personalizacion,
        loading: false,
      });
      conectarRealtime(access_token);
    } catch (e: any) {
      // [v2.1] Errores del usuario (contraseña incorrecta 401, plan lleno 409,
      // datos inválidos 4xx) no son fallas de la app: no van a Soporte. Sí se
      // registran los de red, tiempo de espera y del servidor (5xx).
      const status = e?.response?.status;
      if (!status || status >= 500) errorLogger.log(e, 'Auth/login');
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
      await tokenStorage.guardar(access_token);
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
          // El registro ya exige un RUC/RUT/NIT válido.
          datos_pendientes: [],
        },
        // Un negocio recién registrado siempre arranca en TRIAL (ver
        // auth.py register()) - no hace falta consultarlo al backend.
        suscripcionEstado: 'TRIAL',
        personalizacion: PERSONALIZACION_DEFAULT,
        loading: false,
      });
      conectarRealtime(access_token);
    } catch (e: any) {
      if (!e?.response?.status || e.response.status >= 500) errorLogger.log(e, 'Auth/register');
      set({ loading: false });
      throw e;
    }
  },

  logout: async () => {
    // El logout local (borrar token guardado + limpiar estado + poder
    // navegar a login) es incondicional e inmediato: antes esta funcion
    // esperaba la respuesta del backend SIN timeout antes de limpiar nada,
    // asi que si la conexion quedaba "a medias" (mismo problema de
    // axios+RN en Android documentado arriba, en conLimiteDeTiempo), el
    // usuario tocaba "Cerrar sesion" y se quedaba trabado ahi sin poder
    // salir.
    //
    // El token se captura EXPLICITAMENTE y se manda en el header de esta
    // llamada puntual (ver authApi.logout en api.ts) en vez de depender del
    // interceptor global (que lee tokenStorage.obtener() en cada request).
    // No es que el orden anterior (disparar la llamada antes de borrar)
    // fuera inseguro en la practica - el interceptor ya arranca a leer
    // AsyncStorage de forma sincrona apenas se llama a authApi.logout(),
    // antes de llegar al `await tokenStorage.borrar()` de abajo - pero es
    // fragil depender de ese orden de ejecucion para algo tan importante
    // como poder revocar la sesion. Con el token explicito, la revocacion
    // remota funciona sin importar en que momento se borre el token local.
    // No se espera esta promesa: sigue en vuelo mientras el usuario ya ve
    // la pantalla de login.
    const tokenActual = get().token;
    if (tokenActual) {
      conLimiteDeTiempo(authApi.logout(tokenActual), 5000, 'Tiempo de espera agotado cerrando sesion en el servidor')
        .catch((error) => {
          errorLogger.log(error, 'Auth/logout:revocacion-remota-fallo');
        });
    }

    await tokenStorage.borrar();
    desconectarRealtime();
    set({ token: null, usuario: null, suscripcionEstado: null, personalizacion: PERSONALIZACION_DEFAULT });
  },

  cerrarSesionLocal: () => {
    desconectarRealtime();
    set({ token: null, usuario: null, suscripcionEstado: null, personalizacion: PERSONALIZACION_DEFAULT, loading: false });
  },

  pausarRealtimeEnSegundoPlano: () => {
    // Corta el WebSocket - Android igual restringe/mata conexiones de red
    // en background, asi que no vale la pena mantenerla viva - y anota la
    // hora para que reanudarRealtimeAlVolverAPrimerPlano sepa cuanto tiempo
    // paso. NO toca el token ni la sesion (ver comentario en la interfaz de
    // arriba).
    _ultimoBackgroundEn = Date.now();
    desconectarRealtime();
  },

  reanudarRealtimeAlVolverAPrimerPlano: () => {
    // No se espera esta promesa: no debe bloquear la UI. Ver
    // _reanudarConRevalidacion para el detalle de cuando reconecta de una
    // y cuando valida primero.
    _reanudarConRevalidacion(get, set);
  },

  recargarPersonalizacion: async () => {
    const personalizacion = await _cargarPersonalizacion();
    set({ personalizacion });
  },

  recargarSesion: async () => {
    // Best-effort, en silencio: no toca loadingInicial (no se muestra la
    // pantalla de carga) ni cierra sesion si falla. Solo aplica el
    // resultado si sale bien. Pensado para "autocurar" el caso en que
    // loadToken() entro con el token puesto pero sin poder cargar
    // `usuario` (red caida al abrir la app) - ver DashboardScreen, que la
    // llama al montar si `usuario` esta en null.
    const { token } = get();
    if (!token) return;
    try {
      const { usuario, personalizacion, suscripcionEstado } = await conLimiteDeTiempo(
        _intentarCargarSesion(), 12000, 'Tiempo de espera agotado recargando la sesion'
      );
      set({ usuario, personalizacion, suscripcionEstado });
    } catch (error: any) {
      if (error?.response?.status === 401) {
        errorLogger.log(error, 'Auth/recargarSesion:401-token-invalido');
        await tokenStorage.borrar();
        desconectarRealtime();
        set({ token: null, usuario: null, suscripcionEstado: null, personalizacion: PERSONALIZACION_DEFAULT });
        return;
      }
      // Red caida / timeout: se queda como estaba, sin cerrar sesion.
      errorLogger.log(error, 'Auth/recargarSesion:fallo');
    }
  },

  actualizarSuscripcionEstado: (estado) => {
    set({ suscripcionEstado: estado });
  },

  marcarDatosCompletos: () => {
    const { usuario } = get();
    if (usuario) set({ usuario: { ...usuario, datos_pendientes: [] } });
  },
}));
