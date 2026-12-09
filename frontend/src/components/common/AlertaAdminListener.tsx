/**
 * Escucha eventos de tiempo real de tipo "intento_no_autorizado" (ver
 * notificar_negocio en backend/app/api/v1/endpoints/proveedores.py —
 * eliminar_movimiento/eliminar_proveedor) y le muestra un aviso SOLO al
 * administrador del negocio cuando otro dispositivo intenta borrar algo
 * sin permiso (el backend ya rechaza la acción con 403; esto es
 * únicamente la notificación al admin, no un mecanismo de bloqueo).
 *
 * notificar_negocio empuja el evento a TODOS los dispositivos conectados
 * del negocio (no distingue admin/no-admin a nivel de conexión) — por eso
 * el filtro por `es_admin` ocurre acá, del lado del cliente, antes de
 * mostrar el Toast. Se monta una sola vez en el layout raíz (junto a
 * BannerActualizacion) para que el aviso llegue sin importar en qué
 * pantalla esté el admin.
 */
import { useEffect } from 'react';
import Toast from 'react-native-toast-message';
import { useAuthStore } from '../../store/authStore';
import { useRealtimeStore } from '../../store/realtimeStore';

const ETIQUETAS_ACCION: Record<string, string> = {
  eliminar_movimiento_proveedor: 'eliminar un movimiento de proveedor',
  eliminar_proveedor: 'eliminar un proveedor',
};

export const AlertaAdminListener: React.FC = () => {
  const esAdmin = useAuthStore((s) => s.usuario?.es_admin ?? false);
  const ultimoEvento = useRealtimeStore((s) => s.ultimoEvento);

  useEffect(() => {
    if (!ultimoEvento || !esAdmin) return;
    // [v2.2] Correcciones y solicitudes de anulación de ventas
    if (ultimoEvento.tipo === 'venta_corregida') {
      Toast.show({ type: 'info', text1: `✏️ ${ultimoEvento.data?.usuario || 'Alguien'} corrigió ${ultimoEvento.data?.codigo || 'una venta'}`,
                   text2: ultimoEvento.data?.detalle, visibilityTime: 6000 });
      return;
    }
    if (ultimoEvento.tipo === 'anulacion_solicitada') {
      Toast.show({ type: 'error', text1: `🙋 ${ultimoEvento.data?.usuario || 'Un empleado'} pide anular ${ultimoEvento.data?.codigo || 'una venta'}`,
                   text2: `Motivo: ${ultimoEvento.data?.motivo || '—'} · revísala en Ventas`, visibilityTime: 8000 });
      return;
    }
    if (ultimoEvento.tipo !== 'intento_no_autorizado') return;

    const accion = ETIQUETAS_ACCION[ultimoEvento.data?.accion] || 'una acción restringida';
    const usuario = ultimoEvento.data?.usuario || 'Alguien';

    Toast.show({
      type: 'error',
      text1: '⚠️ Intento sin permiso',
      text2: `${usuario} intentó ${accion}. Se bloqueó automáticamente.`,
      visibilityTime: 6000,
    });
  }, [ultimoEvento, esAdmin]);

  return null;
};
