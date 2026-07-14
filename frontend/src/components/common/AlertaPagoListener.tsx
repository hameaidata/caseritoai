/**
 * Escucha eventos de tiempo real "solicitud_plan" (un negocio pidió el
 * plan mientras Culqi está pausado) y "pago_recibido" (cobro automático
 * exitoso, para cuando Culqi se reactive) y le avisa SOLO al desarrollador
 * (es_superadmin) — nunca al admin de un negocio cliente, ya que estos
 * eventos son sobre OTROS negocios, no el suyo.
 *
 * Mismo patrón que AlertaAdminListener.tsx: notificar_negocio empuja el
 * evento a los dispositivos conectados del negocio_id que se le pase (acá,
 * el del desarrollador — ver suscripcion.py, _negocios_superadmin_ids), y
 * el filtro real ocurre acá del lado del cliente antes de mostrar el Toast.
 * Se monta una sola vez en el layout raíz.
 */
import { useEffect } from 'react';
import Toast from 'react-native-toast-message';
import { useAuthStore } from '../../store/authStore';
import { useRealtimeStore } from '../../store/realtimeStore';

export const AlertaPagoListener: React.FC = () => {
  const esSuperadmin = useAuthStore((s) => s.usuario?.es_superadmin ?? false);
  const ultimoEvento = useRealtimeStore((s) => s.ultimoEvento);

  useEffect(() => {
    if (!ultimoEvento || !esSuperadmin) return;

    if (ultimoEvento.tipo === 'solicitud_plan') {
      const { negocio_nombre, dispositivos, precio_soles } = ultimoEvento.data || {};
      Toast.show({
        type: 'info',
        text1: '💰 Nueva solicitud de plan',
        text2: `${negocio_nombre} pidió ${dispositivos} dispositivo(s) — S/${Number(precio_soles).toFixed(2)}/mes`,
        visibilityTime: 7000,
      });
    }

    if (ultimoEvento.tipo === 'pago_recibido') {
      const { negocio_nombre, monto_soles, plan } = ultimoEvento.data || {};
      Toast.show({
        type: 'success',
        text1: '✅ Pago recibido',
        text2: `${negocio_nombre} pagó S/${Number(monto_soles).toFixed(2)} — ${plan}`,
        visibilityTime: 7000,
      });
    }
  }, [ultimoEvento, esSuperadmin]);

  return null;
};
