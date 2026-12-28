import axios from 'axios';
import { Alert } from 'react-native';
import { router } from 'expo-router';
import { tokenStorage } from './tokenStorage';
import { errorLogger } from './errorLogger';
import { obtenerDispositivo } from './dispositivo';

// URL de la API: EXPO_PUBLIC_API_URL (la define el workflow de build y eas.json).
// [v2] Antes, si faltaba, CUALQUIER build (incluido release) caía a la IP
// local del laptop por HTTP plano — un .aab compilado sin la variable no
// conectaba con nada. Ahora la IP local solo se usa en desarrollo (__DEV__);
// un build release sin la variable apunta al dominio de producción.
const API_PRODUCCION = 'https://caseritoai.hameraidata.com';
const API_DESARROLLO_LOCAL = 'http://192.168.18.25:8000'; // IP del laptop - cambiar si cambia la red

const BASE_URL =
  process.env.EXPO_PUBLIC_API_URL ||
  (__DEV__ ? API_DESARROLLO_LOCAL : API_PRODUCCION);

// [v2.2] Voz: transcribir + interpretar puede pasar de 15 s con señal débil o en frío
export const VOZ_TIMEOUT = 45000;

export const api = axios.create({
  baseURL: `${BASE_URL}/api/v1`,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
    'ngrok-skip-browser-warning': 'true',
  },
});

// Interceptor: adjunta JWT a cada request
api.interceptors.request.use(async (config) => {
  const token = await tokenStorage.obtener();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  // [v2.1] El plan limita teléfonos: el backend identifica este equipo con estos headers.
  const disp = await obtenerDispositivo();
  config.headers['X-Device-Id'] = disp.id;
  config.headers['X-Device-Name'] = disp.nombre;
  return config;
});

// Evita que varios 401 simultaneos (ej. las 4 peticiones en paralelo del
// Dashboard cuando el token vence a mitad de uso) disparen la limpieza de
// sesion cada una por su cuenta - es inofensivo (cerrarSesionLocal es
// idempotente), pero redundante. Solo la primera hace el trabajo; el resto
// solo rechaza su propia promesa como siempre.
let _limpiandoSesionPor401 = false;

// Interceptor: manejo global de errores 401
api.interceptors.response.use(
  (res) => res,
  async (error) => {
    // [v2.1] Un 401 de /auth/login o /auth/register es "contraseña o correo
    // incorrecto", no una sesión vencida: no se registra como error ni se
    // limpia ninguna sesión (la pantalla de login ya muestra el mensaje).
    const esIngreso = /\/auth\/(login|register)$/.test(error.config?.url || '');
    if (error.response?.status === 401 && !esIngreso && !_limpiandoSesionPor401) {
      _limpiandoSesionPor401 = true;
      try {
        // Log ANTES de limpiar sesion - asi queda en la pantalla de Soporte
        // que endpoint exacto devolvio 401 (util para diagnosticar sin
        // acceso a logs del servidor: fue /auth/me al abrir la app? un
        // endpoint cualquiera con token vencido?). errorLogger no importa
        // nada de aca, asi que si puede ir como import normal (sin ciclo).
        errorLogger.log(error, `API/401:${error.config?.method?.toUpperCase()} ${error.config?.url}`);
        await tokenStorage.borrar();
        // Importante: borrar el token guardado NO alcanza. El estado en
        // memoria de useAuthStore (Zustand) no se entera solo de este
        // cambio - sin esto, la app seguia "pensando" que habia sesion
        // activa y se quedaba en pantallas rotas (datos que no cargan,
        // errores repetidos) hasta que el usuario borraba
        // cache/reinstalaba, forzando una relectura del token ya vacio.
        // Import diferido (no al tope del archivo) para evitar el ciclo de
        // imports: authStore.ts tambien importa este archivo (api.ts) para
        // authApi/negocioApi.
        const { useAuthStore } = require('../store/authStore');
        useAuthStore.getState().cerrarSesionLocal();
      } finally {
        _limpiandoSesionPor401 = false;
      }
    }
    // [v2.1] Minutos de voz del plan agotados (402 VOZ_AGOTADA): un solo aviso
    // para todas las pantallas de voz. Al administrador se le ofrece ver el
    // estado de su plan (sin pagos en la app: política de Google Play); a un
    // empleado, avisar al administrador. La pantalla que llamó
    // ve `error.manejado` y no repite el mensaje.
    if (error.response?.status === 402 && error.response?.data?.codigo === 'VOZ_AGOTADA') {
      const d = error.response.data;
      error.manejado = true;
      const botones: any[] = [{ text: 'Entendido', style: 'cancel' }];
      if (d.puede_mejorar) {
        botones.push({ text: 'Ver mi plan', onPress: () => router.push('/suscripcion') });
      }
      Alert.alert('Minutos de voz agotados', String(d.detail), botones);
    }
    return Promise.reject(error);
  }
);

// -- Auth --------------------------------------------------------------------
// [v2] Eliminación de cuenta (política de Google Play) — ver backend cuenta.py
export const cuentaApi = {
  eliminar: (password: string, confirmacion: string) =>
    api.post('/cuenta/eliminar', { password, confirmacion }),
};

// [v2] Páginas públicas exigidas por Google Play (las sirve la misma API)
export const URL_WEB_PUBLICA = BASE_URL;

export const authApi = {
  register: (data: { negocio: { nombre: string; celular: string; ruc: string; pais?: string }; usuario: { nombre: string; email: string; password: string } }) =>
    api.post('/auth/register', data),
  login: (email: string, password: string, liberarDispositivo = false) =>
    api.post('/auth/login', liberarDispositivo
      ? { email, password, liberar_dispositivo: true }
      : { email, password }),
  me: () => api.get('/auth/me'),
  // [v2.1] Negocios antiguos sin RUC/RUT/NIT: el administrador lo completa (funciona con el plan vencido)
  completarDatos: (data: { pais: string; ruc: string }) => api.patch('/auth/completar-datos', data),
  // tokenExplicito: para el logout manual (authStore.ts), que captura el
  // token ANTES de borrarlo del almacenamiento local y lo manda directo
  // aca, sin depender de que el interceptor de arriba llegue a leerlo de
  // AsyncStorage antes de que se borre.
  logout: (tokenExplicito?: string) =>
    api.post('/auth/logout', undefined, tokenExplicito
      ? { headers: { Authorization: `Bearer ${tokenExplicito}` } }
      : undefined),
  sesiones: () => api.get('/auth/sesiones'),
  cambiarPassword: (password_actual: string, password_nuevo: string) =>
    api.patch('/auth/cambiar-password', { password_actual, password_nuevo }),
  recuperarPassword: (email: string) =>
    api.post('/auth/recuperar-password', { email }),
  confirmarRecuperacion: (email: string, codigo: string, password_nuevo: string) =>
    api.post('/auth/confirmar-recuperacion', { email, codigo, password_nuevo }),
};

// -- Suscripcion ---------------------------------------------------------------
export const suscripcionApi = {
  estado: () => api.get('/suscripcion/estado'),
  limite: () => api.get('/suscripcion/limite'),
  planes: () => api.get('/suscripcion/planes'),
  // [v2.1] device_finger_print_id y authentication_3DS: ver CulqiCheckout.tsx (3D Secure).
  // Timeout mayor: el backend espera hasta 20 s a Culqi.
  // [v2.1] plan_id: el plan se elige por su id (tabla planes); num_dispositivos queda por compatibilidad.
  pagar: (culqi_token: string, num_dispositivos: number, device_finger_print_id?: string | null,
          authentication_3DS?: object, plan_id?: string) =>
    api.post('/suscripcion/pagar',
      { culqi_token, num_dispositivos, plan_id, device_finger_print_id: device_finger_print_id || undefined, authentication_3DS },
      { timeout: 30000 }),
  // [v2.1] minutos de voz usados / incluidos del plan en el periodo actual
  consumoVoz: () => api.get('/suscripcion/consumo-voz'),
  // Mientras Culqi este pausado (sin afiliacion aun), esto reemplaza el pago:
  // envia un correo al desarrollador con el plan de interes del negocio.
  solicitarContacto: (dispositivos: number, plan_id?: string) =>
    api.post('/suscripcion/solicitar-contacto', { dispositivos, plan_id }),
  cancelar: () => api.post('/suscripcion/cancelar'),
  adminStats: () => api.get('/suscripcion/admin/stats'),
};

// -- Clientes ------------------------------------------------------------------
export const clientesApi = {
  listar: (q?: string, favoritos?: boolean) =>
    api.get('/clientes', { params: { q, favoritos } }),
  crear: (data: { nombre: string; celular: string; notas?: string }) =>
    api.post('/clientes', data),
  obtener: (id: string) => api.get(`/clientes/${id}`),
  actualizar: (id: string, data: any) => api.patch(`/clientes/${id}`, data),
  eliminar: (id: string) => api.delete(`/clientes/${id}`),
  movimientos: (id: string) => api.get(`/clientes/${id}/movimientos`),
  // [v2.2] Cobro de deuda con uno o varios métodos (como el pago de una venta)
  registrarCobro: (id: string, data: { pagos: { metodo: string; monto: number; referencia?: string }[]; descripcion?: string; transcripcion_voz?: string }) =>
    api.post(`/clientes/${id}/cobro`, data),
  registrarMovimiento: (id: string, data: { tipo: 'FIADO' | 'PAGO'; monto: number; descripcion?: string; transcripcion_voz?: string; producto_id?: string; cantidad?: number; metodo_pago?: string }) =>
    api.post(`/clientes/${id}/movimientos`, data),
  interpretarVoz: (data: { texto?: string; audio_base64?: string }) =>
    api.post('/clientes/voz/interpretar', data, { timeout: VOZ_TIMEOUT }),
  reportePdf: (id: string) =>
    api.get(`/clientes/${id}/reporte-pdf`, { responseType: 'blob' }),
  eliminarMovimiento: (clienteId: string, movimientoId: string) =>
    api.delete(`/clientes/${clienteId}/movimientos/${movimientoId}`),
};

// -- Proveedores -----------------------------------------------------------------
export const proveedoresApi = {
  listar: (q?: string) => api.get('/proveedores', { params: { q } }),
  crear: (data: { nombre: string; celular?: string; ruc?: string; dias_credito?: number; vendedor?: string; direccion?: string; email?: string }) =>
    api.post('/proveedores', data),
  obtener: (id: string) => api.get(`/proveedores/${id}`),
  actualizar: (id: string, data: any) => api.patch(`/proveedores/${id}`, data),
  eliminar: (id: string) => api.delete(`/proveedores/${id}`),
  movimientos: (id: string) => api.get(`/proveedores/${id}/movimientos`),
  registrarMovimiento: (id: string, data: { tipo: 'COMPRA' | 'PAGO'; monto: number; descripcion?: string; transcripcion_voz?: string }) =>
    api.post(`/proveedores/${id}/movimientos`, data),
  interpretarVoz: (data: { texto?: string; audio_base64?: string }) =>
    api.post('/proveedores/voz/interpretar', data, { timeout: VOZ_TIMEOUT }),
  eliminarMovimiento: (proveedorId: string, movimientoId: string) =>
    api.delete(`/proveedores/${proveedorId}/movimientos/${movimientoId}`),
  // Corrige descripcion/numero_comprobante de un movimiento YA guardado.
  // A diferencia de eliminar, esto lo puede usar cualquier usuario del
  // negocio (no solo el admin) - ver MovimientoProveedorUpdate en el backend.
  actualizarMovimiento: (proveedorId: string, movimientoId: string, data: { descripcion?: string; numero_comprobante?: string }) =>
    api.patch(`/proveedores/${proveedorId}/movimientos/${movimientoId}`, data),
};

// -- Admin -----------------------------------------------------------------------
export const adminApi = {
  usuarios: () => api.get('/admin/usuarios'),
  crearUsuario: (data: { nombre: string; email: string; password: string; es_admin?: boolean }) =>
    api.post('/admin/usuarios', data),
  cambiarPasswordUsuario: (usuarioId: string, password_nuevo: string) =>
    api.patch(`/admin/usuarios/${usuarioId}/password`, { password_nuevo }),
  desactivarUsuario: (usuarioId: string) => api.delete(`/admin/usuarios/${usuarioId}`),
  sesiones: () => api.get('/admin/sesiones'),
  cerrarSesion: (sesionId: string) => api.delete(`/admin/sesiones/${sesionId}`),
  // [v2.1] cupo del plan: { max_dispositivos, en_uso, ultimo_intento_bloqueado }
  resumenDispositivos: () => api.get('/admin/dispositivos/resumen'),
};

// -- Sistema (solo es_superadmin, dueno de la plataforma) ------------------------
// -- [v2.1] Planes, cuentas Culqi, modelos de IA y consumo (solo superadmin) ---
export const planesAdminApi = {
  planes: () => api.get('/sistema/planes'),
  crearPlan: (data: any) => api.post('/sistema/planes', data),
  editarPlan: (id: string, data: any) => api.patch(`/sistema/planes/${id}`, data),
  cuentas: () => api.get('/sistema/cuentas-culqi'),
  // [v2.3] URL del webhook de Culqi (con su clave) para pegarla en CulqiPanel
  webhookCulqi: () => api.get<{ url: string; evento: string }>('/sistema/webhook-culqi'),
  crearCuenta: (data: any) => api.post('/sistema/cuentas-culqi', data),
  editarCuenta: (id: string, data: any) => api.patch(`/sistema/cuentas-culqi/${id}`, data),
  modelos: () => api.get('/sistema/modelos-ia'),
  editarModelo: (modelo: string, data: any) => api.patch(`/sistema/modelos-ia/${encodeURIComponent(modelo)}`, data),
  ia: () => api.get('/sistema/ia'),
  editarIa: (data: any) => api.patch('/sistema/ia', data),
  // [v2.1] fórmula del precio automático (la base de datos recalcula los planes al guardar)
  parametrosPrecio: () => api.get('/sistema/parametros-precio'),
  editarParametrosPrecio: (data: any) => api.patch('/sistema/parametros-precio', data),
  precioSimulado: (dispositivos: number, minutos: number) =>
    api.get('/sistema/precio-simulado', { params: { dispositivos, minutos } }),
  consumo: (params?: { desde?: string; hasta?: string; tipo_cambio?: number }) =>
    api.get('/sistema/consumo-ia', { params }),
};

export const sistemaApi = {
  obtener: () => api.get('/admin/sistema'),
  actualizar: (data: {
    culqi_public_key?: string;
    culqi_secret_key?: string;
    openai_api_key?: string;
    trial_days?: number;
    trial_operations_per_day?: number;
    max_dispositivos_por_negocio?: number;
    plan_1_dispositivo_cents?: number;
    plan_3_dispositivos_cents?: number;
    plan_5_dispositivos_cents?: number;
    plan_10_dispositivos_cents?: number;
  }) => api.patch('/admin/sistema', data),
};

// -- [v2.2] Compras a proveedores y cuentas por pagar --------------------------------
const archivoForm = (campo: string, archivo: { uri: string; name: string; mimeType?: string }, mimePorDefecto: string, extra?: Record<string, string>) => {
  const form = new FormData();
  form.append(campo, { uri: archivo.uri, name: archivo.name, type: archivo.mimeType || mimePorDefecto } as any);
  Object.entries(extra || {}).forEach(([k, v]) => form.append(k, v));
  return form;
};

export const comprasApi = {
  catalogos: () => api.get('/compras/catalogos'),
  listar: (params: { proveedor_id?: string; estado?: string; desde?: string; hasta?: string; limite?: number; inventario?: string } = {}) =>
    api.get('/compras', { params }),
  obtener: (id: string) => api.get(`/compras/${id}`),
  registrar: (data: any) => api.post('/compras', data),
  /** reembolso: si ya estaba pagada, DEVUELTO = el proveedor devuelve · DESCONTAR = se descuenta de otras compras */
  anular: (id: string, reembolso?: 'DEVUELTO' | 'DESCONTAR') => api.delete(`/compras/${id}`, { params: reembolso ? { reembolso } : {} }),
  vistaAnulacion: (id: string) => api.get(`/compras/${id}/anulacion`),
  comprobanteExiste: (proveedorId: string, serie: string | null, numero: string) =>
    api.get('/compras/comprobante-existe', { params: { proveedor_id: proveedorId, numero, ...(serie ? { serie } : {}) } }),
  asociarLinea: (compraId: string, lineaId: string, data: { destino?: string; producto_id?: string; factor?: number; precio_venta?: number; nombre_producto?: string }) =>
    api.patch(`/compras/${compraId}/lineas/${lineaId}`, data),
  agregarLineas: (compraId: string, lineas: any[]) => api.post(`/compras/${compraId}/lineas`, { lineas }),
  marcarInventario: (compraId: string, estado: 'NO_APLICA' | 'PENDIENTE') => api.patch(`/compras/${compraId}/inventario`, { estado }),
  pendientes: () => api.get('/compras/pendientes'),
  configuracion: () => api.get('/compras/configuracion'),
  guardarConfiguracion: (data: { alerta_perdida: boolean; productos_nuevos: string; pedir_precio: boolean }) =>
    api.put('/compras/configuracion', data),
  revisarBorrador: (data: any) => api.post('/compras/borrador', data),
  registrarPago: (data: { proveedor_id: string; monto: number; fecha?: string; medio_pago: string; numero_operacion?: string; compra_id?: string; descripcion?: string }) =>
    api.post('/compras/pagos', data),
  eliminarPago: (id: string) => api.delete(`/compras/pagos/${id}`),
  cuentasPorPagar: () => api.get('/compras/cuentas-por-pagar'),
  estadoCuenta: (proveedorId: string, params: { desde?: string; hasta?: string } = {}) =>
    api.get(`/compras/estado-cuenta/${proveedorId}`, { params }),
  estadoCuentaExcel: (proveedorId: string, params: { desde?: string; hasta?: string } = {}) =>
    api.get(`/compras/estado-cuenta/${proveedorId}`, { params: { ...params, formato: 'xlsx' }, responseType: 'blob' }),
  plantillaExcel: () => api.get('/compras/plantilla-excel', { responseType: 'blob' }),
  importarExcel: (archivo: { uri: string; name: string; mimeType?: string }) =>
    api.post('/compras/importar-excel', archivoForm('archivo', archivo, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
      { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 120000 }),
  confirmarLote: (data: { compras: any[]; pagos: any[] }) => api.post('/compras/lote', data, { timeout: 120000 }),
  interpretarVoz: (data: { audio_base64?: string; texto?: string; proveedor_id?: string | null }) =>
    api.post('/compras/voz/interpretar', data, { timeout: 90000 }),
  /** [v2.2] Datos del producto y de su última compra (para llenar la línea sola). */
  ultimaCompra: (productoId: string, proveedorId?: string | null) =>
    api.get(`/compras/productos/${productoId}/ultima-compra`, { params: proveedorId ? { proveedor_id: proveedorId } : {} }),
  servicioDocumentos: () => api.get('/compras/documentos/servicio'),
  solicitarDocumentos: (mensaje?: string) => api.post('/compras/documentos/solicitar', { mensaje }),
  leerDocumento: (archivo: { uri: string; name: string; mimeType?: string }, proveedorId?: string) =>
    api.post('/compras/documentos/leer', archivoForm('archivo', archivo, 'application/octet-stream', proveedorId ? { proveedor_id: proveedorId } : undefined),
      { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 120000 }),
  costosPorProveedor: (productoId: string) => api.get(`/compras/productos/${productoId}/proveedores`),
};

// -- Panel de desarrollador (solo es_superadmin) -----------------------------------
export const adminNegociosApi = {
  listar: () => api.get('/suscripcion/admin/negocios'),
  // [v2.3] Enlace de pago fuera de la app (página /pagar de la landing), para WhatsApp o correo
  enlacePago: (negocioId: string) =>
    api.post<{ url: string; expira_en: string; celular?: string | null; mensaje_whatsapp: string }>(
      `/suscripcion/admin/negocios/${negocioId}/enlace-pago`),
  confirmarPago: (negocioId: string, data: { dispositivos: number; monto_cents: number; dias?: number }) =>
    api.post(`/suscripcion/admin/negocios/${negocioId}/confirmar-pago`, data),
  actualizarOpenaiKey: (negocioId: string, data: { openai_api_key?: string | null }) =>
    api.patch(`/suscripcion/admin/negocios/${negocioId}/openai-key`, data),
  // [v2.1] Corregir país y RUC/RUT/NIT de cualquier negocio
  // [v2.2] Servicio adicional de lectura de boletas/facturas (foto o PDF)
  configurarLecturaDocumentos: (negocioId: string, data: { activa: boolean; cupo: number }) =>
    api.patch(`/suscripcion/admin/negocios/${negocioId}/lectura-documentos`, data),
  corregirIdentificacion: (negocioId: string, data: { pais: string; ruc: string }) =>
    api.patch(`/suscripcion/admin/negocios/${negocioId}/identificacion`, data),
};

// -- Negocio / Personalizacion ----------------------------------------------------
export const negocioApi = {
  personalizacion: () => api.get('/negocio/personalizacion'),
  actualizarPersonalizacion: (data: {
    color_primario?: string | null;
    color_secundario?: string | null;
    logo_base64?: string | null;
    yape_qr_base64?: string | null;
    plin_qr_base64?: string | null;
  }) => api.patch('/negocio/personalizacion', data),
  configuracion: () => api.get('/negocio/configuracion'),
  // openai_api_key ya no es editable aca - ver adminNegociosApi.actualizarOpenaiKey
  actualizarConfiguracion: (data: { max_dispositivos?: number }) =>
    api.patch('/negocio/configuracion', data),
  // [v2.1] RUC, dirección y régimen tributario: cabecera de los reportes contables.
  datosFiscales: () => api.get('/negocio/datos-fiscales'),
  actualizarDatosFiscales: (data: { ruc?: string | null; direccion?: string | null; regimen_tributario?: string | null }) =>
    api.patch('/negocio/datos-fiscales', data),
};

// -- Reportes ----------------------------------------------------------------------
export type TipoDashboard = 'resumen' | 'fiados' | 'inventario' | 'resultados';

export const reportesApi = {
  general: (periodo: 'hoy' | 'semana' | 'mes', formato: 'pdf' | 'excel') =>
    api.get('/reportes/general', { params: { periodo, formato }, responseType: 'blob' }),
  // Dashboards de la pestaña Reportes (Resumen/Fiados/Inventario/Resultados).
  // JSON para pintar la vista en pantalla — no usa blob.
  dashboard: (tipo: TipoDashboard, periodo: 'hoy' | 'semana' | 'mes') =>
    api.get(`/reportes/dashboard/${tipo}`, { params: { periodo, formato: 'json' } }),
  // Mismo endpoint, pero pidiendo el archivo para descargar/compartir.
  dashboardArchivo: (tipo: TipoDashboard, periodo: 'hoy' | 'semana' | 'mes', formato: 'pdf' | 'excel') =>
    api.get(`/reportes/dashboard/${tipo}`, { params: { periodo, formato }, responseType: 'blob' }),
  // [v2.1] Reportes contables mensuales para el contador (ver app/reportes-contables.tsx).
  contable: (tipo: TipoContable, anio: number, mes: number, formato: 'pdf' | 'excel') =>
    api.get(`/reportes/contables/${tipo}`, { params: { anio, mes, formato }, responseType: 'blob', timeout: 60000 }),
};

export type TipoContable = 'resultados' | 'ventas' | 'cobrar' | 'inventario' | 'compras';

// -- Inventario ----------------------------------------------------------------
export const inventarioApi = {
  // Categorias
  listarCategorias: () => api.get('/inventario/categorias'),
  crearCategoria: (data: { nombre: string; color?: string; icono?: string }) =>
    api.post('/inventario/categorias', data),
  actualizarCategoria: (id: string, data: any) =>
    api.patch(`/inventario/categorias/${id}`, data),

  // Productos
  listarProductos: (q?: string, categoriaId?: string, soloAlertas?: boolean) =>
    api.get('/inventario/productos', { params: { q, categoria_id: categoriaId, solo_alertas: soloAlertas } }),
  crearProducto: (data: any) => api.post('/inventario/productos', data),
  obtenerProducto: (id: string) => api.get(`/inventario/productos/${id}`),
  actualizarProducto: (id: string, data: any) => api.patch(`/inventario/productos/${id}`, data),
  eliminarProducto: (id: string) => api.delete(`/inventario/productos/${id}`),
  ajustarStock: (id: string, data: { cantidad: number; descripcion?: string }) =>
    api.post(`/inventario/productos/${id}/ajuste`, data),
  // [v2.2] Precios de venta (solo administrador)
  preciosPendientes: () => api.get('/inventario/precios/pendientes'),
  guardarPrecios: (items: { producto_id: string; precio_venta: number }[], origen: 'MANUAL' | 'EXCEL' = 'MANUAL') =>
    api.put('/inventario/precios', { items, origen }),
  preciosExcel: (todos = false) => api.get('/inventario/precios/excel', { params: { todos }, responseType: 'blob' }),
  importarPreciosExcel: (archivo: { uri: string; name: string; mimeType?: string }) => {
    const form = new FormData();
    form.append('archivo', { uri: archivo.uri, name: archivo.name, type: archivo.mimeType || 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' } as any);
    return api.post('/inventario/precios/importar-excel', form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 120000 });
  },
  historialPrecios: (id: string) => api.get(`/inventario/productos/${id}/historial-precios`),
  kardexProducto: (id: string, proveedorId?: string) =>
    api.get(`/inventario/productos/${id}/kardex`, { params: proveedorId ? { proveedor_id: proveedorId } : undefined }),

  // Carga masiva por Excel — plantilla con TODOS los campos necesarios
  // para vender (SKU opcional, el resto de datos si obligatorios/validados).
  descargarPlantillaExcel: () =>
    api.get('/inventario/productos/plantilla-excel', { responseType: 'blob' }),
  // [v2.2] vistaPrevia: solo revisa (códigos que ya existen); decisiones: {codigo: 'actual'|'nuevo'}
  // [v2.2] Productos duplicados (solo administrador)
  duplicados: () => api.get('/inventario/duplicados'),
  fusionarDuplicados: (data: { conservar_id: string; fusionar_ids: string[]; nombre?: string }) =>
    api.post('/inventario/duplicados/fusionar', data),
  importarProductosExcel: (archivo: { uri: string; name: string; mimeType?: string },
                           opciones?: { vistaPrevia?: boolean; decisiones?: Record<string, 'actual' | 'nuevo'> }) => {
    const form = new FormData();
    // React Native's FormData acepta este shape { uri, name, type } aunque
    // el tipo de TS de FormData no lo declare - es el patron estandar de
    // Expo/RN para subir archivos.
    form.append('archivo', {
      uri: archivo.uri,
      name: archivo.name,
      type: archivo.mimeType || 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    } as any);
    if (opciones?.decisiones) form.append('decisiones', JSON.stringify(opciones.decisiones));
    return api.post('/inventario/productos/importar-excel', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      params: { vista_previa: !!opciones?.vistaPrevia },
      timeout: 60000,
    });
  },

  // Alertas
  alertas: () => api.get('/inventario/alertas'),
};

// -- Ventas ----------------------------------------------------------------------
export const ventasApi = {
  listar: (clienteId?: string) =>
    api.get('/ventas', { params: { cliente_id: clienteId } }),
  crear: (data: {
    tipo_pago: string;
    metodo_pago?: string;
    cliente_id?: string;
    igv?: number;
    notas?: string;
    detalles: { producto_id?: string; descripcion: string; cantidad: number; precio_unitario: number; descuento?: number }[];
    pagos?: { metodo: string; monto: number; referencia?: string }[];   // [v2.2] pago dividido
  }) => api.post('/ventas', data),
  obtener: (id: string) => api.get(`/ventas/${id}`),
  anular: (id: string) => api.delete(`/ventas/${id}`),
  // [v2.2] Correcciones y anulación
  corregirPago: (id: string, data: { pagos: { metodo: string; monto: number }[]; cliente_id?: string; motivo?: string }) =>
    api.patch(`/ventas/${id}/pago`, data),
  corregirProductos: (id: string, data: { detalles: any[]; pagos: { metodo: string; monto: number }[]; cliente_id?: string; motivo?: string }) =>
    api.put(`/ventas/${id}/productos`, data),
  anularConMotivo: (id: string, motivo: string) => api.post(`/ventas/${id}/anular`, { motivo }),
  solicitarAnulacion: (id: string, motivo: string) => api.post(`/ventas/${id}/solicitar-anulacion`, { motivo }),
  rechazarAnulacion: (id: string) => api.post(`/ventas/${id}/rechazar-anulacion`),
  historial: (id: string) => api.get(`/ventas/${id}/historial`),
  solicitudesAnulacion: () => api.get('/ventas', { params: { solicitudes: true } }),
  interpretarVoz: (data: { texto?: string; audio_base64?: string }) =>
    api.post('/ventas/voz/interpretar', data, { timeout: VOZ_TIMEOUT }),
  // [v2.2] Audio como archivo (sin base64: ~33% menos datos y nada que convertir en el celular).
  // El servidor devuelve los productos ya emparejados con el inventario.
  voz: (data: { uri?: string; texto?: string }) => {
    const form = new FormData();
    if (data.uri) form.append('audio', { uri: data.uri, name: 'venta.m4a', type: 'audio/m4a' } as any);
    if (data.texto) form.append('texto', data.texto);
    return api.post<VozVentaRespuesta>('/ventas/voz', form, {
      headers: { 'Content-Type': 'multipart/form-data' }, timeout: VOZ_TIMEOUT,
    });
  },
  // "Así llaman a este producto": la próxima vez la voz lo encuentra directo
  aprenderVoz: (alias: string, producto_id: string) => api.post('/ventas/voz/aprender', { alias, producto_id }),
};

export interface CandidatoVoz { producto_id: string; nombre: string; precio_venta: number }
export interface ItemVozVenta {
  nombre_buscado: string;
  cantidad: number;
  unidad?: string | null;
  producto_id?: string | null;
  producto_nombre?: string | null;
  precio_venta?: number | null;
  confianza?: 'alta' | 'media' | 'baja';
  candidatos?: CandidatoVoz[];
}
export interface VozVentaRespuesta { items: ItemVozVenta[]; texto_original: string; fuente?: string }
