import { create } from 'zustand';
import * as SecureStore from 'expo-secure-store';
import { authApi, negocioApi } from '../services/api';
import { conectarRealtime, desconectarRealtime } from '../services/realtime';

export interface Personalizacion {
  color_primario: string | null;
  color_secundario: string | null;
  logo_base64: string | null;
  // QR de cobro rápido para ventas (configurado por el admin)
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
    // es_superadmin es exclusivo del dueño de la plataforma (Hamer) — solo
    // así se muestra la pantalla de configuración del sistema.
    es_superadmin: boolean;
  } | null;
  personalizacion: Personalizacion;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (negocio: { nombre: string; celular: string }, usuario: { nombre: string; email: string; password: string }) => Promise<void>;
  logout: () => Promise<void>;
  loadToken: () => Promise<void>;
  recargarPersonalizacion: () => Promise<void>;
  // Limpia SOLO el estado en memoria (Zustand), sin llamar al backend ni
  // tocar SecureStore — lo usa el interceptor de api.ts cuando cualquier
  // request responde 401, para que la app se entere en el momento de que
  // la sesión ya no es válida y navegue a login. Antes, el interceptor
  // borraba el token de SecureStore pero el estado en memoria seguía
  // creyendo que había sesión activa — la app quedaba "viva" pero rota
  // (pantallas en blanco / errores repetidos) hasta que el usuario
  // borraba caché o reinstalaba, que era la única forma de forzar una
  // relectura de SecureStore (ya vacío) y recién ahí volver al login.
  cerrarSesionLocal: () => void;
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
      // Antes no se copiaban estos dos campos aunque el backend sí los manda:
      // el QR de cobro nunca se mostraba en ningún módulo (ventas ni fiados).
      yape_qr_base64: res.data.yape_qr_base64 || null,
      plin_qr_base64: res.data.plin_qr_base64 || null,
    };
  } catch {
    return PERSONALIZACION_DEFAULT;
  }
}

type SesionCargada = { usuario: AuthState['usuario']; personalizacion: Personalizacion };

async function _intentarCargarSesion(): Promise<SesionCargada> {
  // En paralelo, no en secuencia — antes cada apertura de la app esperaba
  // primero /auth/me y RECIÉN DESPUÉS pedía la personalización, sumando los
  // dos tiempos de respuesta. Con el backend en Lambda + Neon (que se
  // duerme cuando no hay uso — ver README_DEPLOY.md), un solo "cold start"
  // ya se siente lento; dos en fila lo hacía peor.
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
  loading: true,

  loadToken: async () => {
    set({ loading: true });
    const token = await SecureStore.getItemAsync('access_token');
    if (!token) {
      set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loading: false });
      return;
    }

    // Hasta 2 intentos antes de rendirse. Importante: un timeout o error de
    // red (ej. "cold start" de Lambda/Neon tras un rato sin uso — se
    // duermen para no cobrar de más, ver README_DEPLOY.md) NO es lo mismo
    // que un token inválido. Antes, cualquier error acá borraba la sesión y
    // mandaba al usuario de vuelta al login — aunque su token siguiera
    // siendo válido y el problema fuera solo que el backend tardó en
    // despertar. Ahora solo se cierra sesión ante un 401 real.
    for (let intento = 1; intento <= 2; intento++) {
      try {
        const { usuario, personalizacion } = await _intentarCargarSesion();
        set({ token, usuario, personalizacion, loading: false });
        conectarRealtime(token);
        return;
      } catch (error: any) {
        if (error?.response?.status === 401) {
          await SecureStore.deleteItemAsync('access_token');
          set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loading: false });
          return;
        }
        if (intento === 2) {
          // Seguimos sin poder validar contra el backend (red caída, o
          // Lambda/Neon tardando demasiado). No borramos el token — sigue
          // siendo válido hasta que el backend diga lo contrario — pero
          // soltamos el loading para no dejar al usuario atascado
          // mirando la pantalla de carga para siempre.
          set({ token, loading: false });
        }
      }
    }
  },

  login: async (email, password) => {
    set({ loading: true });
    try {
      const res = await authApi.login(email, password);
      const { access_token, nombre_negocio, negocio_id, usuario_id, es_admin } = res.data;
      await SecureStore.setItemAsync('access_token', access_token);
      const me = await authApi.me();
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
      set({ loading: false });
      throw e;
    }
  },

  register: async (negocio, usuario) => {
    set({ loading: true });
    try {
      const res = await authApi.register({ negocio, usuario });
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
          // Un negocio recién registrado nunca es dueño de la plataforma.
          es_superadmin: false,
        },
        personalizacion: PERSONALIZACION_DEFAULT,
        loading: false,
      });
      conectarRealtime(access_token);
    } catch (e) {
      set({ loading: false });
      throw e;
    }
  },

  logout: async () => {
    // Cierra la sesión en el servidor (invalida este token en la DB)
    try { await authApi.logout(); } catch { /* si falla, igual limpiamos localmente */ }
    await SecureStore.deleteItemAsync('access_token');
    desconectarRealtime();
    set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT });
  },

  cerrarSesionLocal: () => {
    desconectarRealtime();
    set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loading: false });
  },

  recargarPersonalizacion: async () => {
    const personalizacion = await _cargarPersonalizacion();
    set({ personalizacion });
  },
}));
