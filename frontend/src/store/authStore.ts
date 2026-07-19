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
  // Reintenta /auth/me + personalizacion EN SEGUNDO PLANO, sin tocar
  // loadingInicial ni mostrar la pantalla de carga. Pensado para el caso en
  // que loadToken() tuvo que rendirse por red caida/timeout dejando el
  // token puesto pero `usuario` en null (ver comentario largo en
  // _procesoLoadToken) - la app entra a Home igual (hay token), pero el
  // saludo/nombre del negocio y los accesos de admin quedan vacios hasta
  // que esto se vuelva a intentar con exito. Si falla de nuevo, no hace
  // nada (no cierra sesion) - solo un 401 real la cierra.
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
    await conLimiteDeTiempo(authApi.me(), 8000, 'Tiempo de espera agotado revalidando la sesion');
    conectarRealtime(token);
  } catch (error: any) {
    if (error?.response?.status === 401) {
      errorLogger.log(error, 'Auth/revalidarAlVolver:401-token-invalido');
      await tokenStorage.borrar();
      set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT });
      return;
    }
    // Red caida / timeout / servidor lento: no se toca la sesion, pero
    // tampoco se sabe con certeza que sigue viva - se reconecta igual como
    // mejor esfuerzo.
    conectarRealtime(token);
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

// Cuerpo real de loadToken(), separado en una funcion aparte para poder
// correrlo dentro de una carrera (Promise.race) contra el timeout global de
// 25s en la definicion del store, sin duplicar la logica de reintentos.
//
// Historial: esto ANTES leia el token via expo-secure-store (cifrado por
// el Android Keystore). Se confirmo en un dispositivo real que esa lectura
// podia quedar en un estado danado que ni reintentos con timeout ni varios
// minutos de espera resolvian solos - la unica forma de destrabar la app
// era borrar TODO el almacenamiento desde Ajustes de Android (lo que de
// paso regenera la clave de Keystore). Se volvia mucho mas probable cuando
// el usuario tuvo MUCHAS apps abiertas a la vez en segundo plano y despues
// las descartaba todas de un tiron desde recientes - el Keystore quedaba
// saturado/corrupto liberando esa memoria. Por eso ahora el token se guarda
// con AsyncStorage (ver tokenStorage.ts) en vez de SecureStore - se elimino
// la dependencia del Keystore de raiz. Se deja igual la logica de
// reintentos/timeout de abajo como red de seguridad general (por si la
// lectura falla puntualmente por cualquier otro motivo), no porque siga
// habiendo un problema de Keystore especifico.
async function _procesoLoadToken(
  miGeneracion: number,
  aplicarSiVigente: (cambios: Partial<AuthState>) => void
): Promise<void> {
  // Marca de diagnostico temporal (ver comentario largo arriba): si esto
  // aparece en Soporte mucho despues de "bundle evaluado" (_layout.tsx),
  // el JS ya estaba corriendo pero algo dentro de este archivo tardo. Si
  // en cambio "bundle evaluado" YA aparece muy tarde, el problema es
  // anterior a cualquier JS (bridge/modulos nativos).
  errorLogger.log('antes de leer el token guardado', 'DIAG/loadToken');
  let token: string | null = null;
  let lecturaOk = false;
  for (let intentoLectura = 1; intentoLectura <= 3 && !lecturaOk; intentoLectura++) {
    try {
      token = await conLimiteDeTiempo(
        tokenStorage.obtener(),
        7000,
        'Tiempo de espera agotado leyendo la sesion guardada'
      );
      lecturaOk = true;
    } catch (error: any) {
      errorLogger.log(error, `Auth/loadToken:lectura-fallo-intento-${intentoLectura}`);
      if (intentoLectura === 3) {
        // Tras 3 intentos reales fallidos, se suelta loadingInicial para no
        // dejar al usuario atascado mirando la pantalla de carga para
        // siempre, y se borra la entrada (best-effort, si tambien falla no
        // importa) para que la proxima apertura no vuelva a chocar contra
        // lo mismo.
        try {
          await tokenStorage.borrar();
        } catch (errorLimpieza) {
          errorLogger.log(errorLimpieza, 'Auth/loadToken:no-se-pudo-limpiar-entrada-danada');
        }
        aplicarSiVigente({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
        return;
      }
      // Pequeña pausa antes de reintentar.
      await new Promise((r) => setTimeout(r, 600));
    }
  }

  errorLogger.log('token leido ok', 'DIAG/loadToken');

  if (!token) {
    // Lectura exitosa y realmente no hay token guardado (nunca inicio
    // sesion, o cerro sesion manualmente antes) - aca si corresponde
    // mostrar el login.
    aplicarSiVigente({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
    return;
  }

  // Hasta 2 intentos antes de rendirse. Importante: un timeout o error de
  // red (ej. "cold start" de Lambda/Neon tras un rato sin uso - se duermen
  // para no cobrar de mas, ver README_DEPLOY.md) NO es lo mismo que un
  // token invalido. Ahora solo se cierra sesion ante un 401 real.
  for (let intento = 1; intento <= 2; intento++) {
    try {
      const { usuario, personalizacion } = await conLimiteDeTiempo(
        _intentarCargarSesion(), 12000, 'Tiempo de espera agotado validando la sesion'
      );
      aplicarSiVigente({ token, usuario, personalizacion, loadingInicial: false });
      if (miGeneracion === _generacionLoadToken) conectarRealtime(token);
      return;
    } catch (error: any) {
      if (error?.response?.status === 401) {
        errorLogger.log(error, 'Auth/loadToken:401-token-invalido');
        await tokenStorage.borrar();
        aplicarSiVigente({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
        return;
      }
      if (intento === 2) {
        // Seguimos sin poder validar contra el backend (red caida, o
        // Lambda/Neon tardando demasiado). No borramos el token - sigue
        // siendo valido hasta que el backend diga lo contrario - pero
        // soltamos loadingInicial para no dejar al usuario atascado
        // mirando la pantalla de carga para siempre.
        errorLogger.log(error, 'Auth/loadToken:reintentos-agotados');
        aplicarSiVigente({ token, loadingInicial: false });
      }
    }
  }
}

export const useAuthStore = create<AuthState>((set, get) => ({
  token: null,
  usuario: null,
  personalizacion: PERSONALIZACION_DEFAULT,
  loadingInicial: true,
  loading: false,

  loadToken: async () => {
    _generacionLoadToken += 1;
    const miGeneracion = _generacionLoadToken;
    set({ loadingInicial: true });

    // Aplica un resultado SOLO si nadie mas (un loadToken() mas nuevo, o el
    // usuario tocando el escape manual de LoadingScreen) tomo la posta
    // mientras esto corria en segundo plano. Sin esto, un intento viejo y
    // lento podia llegar tarde y pisar la pantalla de login a medio uso.
    const aplicarSiVigente = (cambios: Partial<AuthState>) => {
      if (miGeneracion === _generacionLoadToken) set(cambios);
    };

    const trabajo = _procesoLoadToken(miGeneracion, aplicarSiVigente);

    // Red de seguridad final: sin importar que pase adentro de
    // _procesoLoadToken, la pantalla de carga se suelta si o si a los 10s
    // y manda a login - pedido explicito del usuario tras confirmar (con
    // capturas de logcat en vivo) que un arranque sano tarda bajo medio
    // segundo (+350-420ms) en este dispositivo; pasados 10s sin resolver,
    // algo esta genuinamente mal (red caida, Lambda/Neon sin responder,
    // etc.) y no vale la pena seguir esperando - mejor mostrar login y que
    // el usuario decida.
    await Promise.race([
      trabajo,
      new Promise<void>(resolve => setTimeout(resolve, 10000)),
    ]);

    if (miGeneracion === _generacionLoadToken && get().loadingInicial) {
      errorLogger.log(new Error('loadToken no resolvio en 10s - se fuerza a mostrar el login'), 'Auth/loadToken:timeout-global');
      // Invalidamos esta generacion (igual que hace escaparCargaInicial)
      // antes de soltar loadingInicial: si _procesoLoadToken sigue vivo en
      // segundo plano y resuelve mas tarde, aplicarSiVigente() va a
      // descartar ese resultado en vez de aplicarlo - sin esto, un login
      // manual que el usuario haga mientras tanto podia quedar pisado por
      // una respuesta vieja y tardia.
      _generacionLoadToken += 1;
      set({ loadingInicial: false });
    }
  },

  escaparCargaInicial: () => {
    // Invalida cualquier loadToken() en curso (ver _generacionLoadToken) y
    // libera la pantalla de carga de inmediato. No borra el token
    // guardado - si el usuario vuelve a abrir la app mas tarde y todo
    // responde normal, entra directo sin pedirle nada.
    _generacionLoadToken += 1;
    desconectarRealtime();
    set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loadingInicial: false });
  },

  login: async (email, password) => {
    set({ loading: true });
    try {
      const res = await conLimiteDeTiempo(
        authApi.login(email, password), 20000, 'El servidor esta tardando en responder. Intenta de nuevo en unos segundos.'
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
    set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT });
  },

  cerrarSesionLocal: () => {
    desconectarRealtime();
    set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loading: false });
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
      const { usuario, personalizacion } = await conLimiteDeTiempo(
        _intentarCargarSesion(), 12000, 'Tiempo de espera agotado recargando la sesion'
      );
      set({ usuario, personalizacion });
    } catch (error: any) {
      if (error?.response?.status === 401) {
        errorLogger.log(error, 'Auth/recargarSesion:401-token-invalido');
        await tokenStorage.borrar();
        desconectarRealtime();
        set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT });
        return;
      }
      // Red caida / timeout: se queda como estaba, sin cerrar sesion.
      errorLogger.log(error, 'Auth/recargarSesion:fallo');
    }
  },
}));
