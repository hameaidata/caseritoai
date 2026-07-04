import { create } from 'zustand';
import * as SecureStore from 'expo-secure-store';
import { authApi, negocioApi } from '../services/api';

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
  } | null;
  personalizacion: Personalizacion;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (negocio: { nombre: string; celular: string }, usuario: { nombre: string; email: string; password: string }) => Promise<void>;
  logout: () => Promise<void>;
  loadToken: () => Promise<void>;
  recargarPersonalizacion: () => Promise<void>;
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

export const useAuthStore = create<AuthState>((set, get) => ({
  token: null,
  usuario: null,
  personalizacion: PERSONALIZACION_DEFAULT,
  loading: true,

  loadToken: async () => {
    set({ loading: true });
    const token = await SecureStore.getItemAsync('access_token');
    if (token) {
      try {
        const res = await authApi.me();
        const personalizacion = await _cargarPersonalizacion();
        set({
          token,
          usuario: {
            id: res.data.usuario_id,
            nombre: res.data.nombre,
            email: res.data.email,
            negocio_id: res.data.negocio_id,
            nombre_negocio: res.data.nombre_negocio,
            es_admin: res.data.es_admin,
          },
          personalizacion,
          loading: false,
        });
      } catch {
        await SecureStore.deleteItemAsync('access_token');
        set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loading: false });
      }
    } else {
      set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT, loading: false });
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
        },
        personalizacion,
        loading: false,
      });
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
        },
        personalizacion: PERSONALIZACION_DEFAULT,
        loading: false,
      });
    } catch (e) {
      set({ loading: false });
      throw e;
    }
  },

  logout: async () => {
    // Cierra la sesión en el servidor (invalida este token en la DB)
    try { await authApi.logout(); } catch { /* si falla, igual limpiamos localmente */ }
    await SecureStore.deleteItemAsync('access_token');
    set({ token: null, usuario: null, personalizacion: PERSONALIZACION_DEFAULT });
  },

  recargarPersonalizacion: async () => {
    const personalizacion = await _cargarPersonalizacion();
    set({ personalizacion });
  },
}));
