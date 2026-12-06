import { Alert, Linking } from 'react-native';
import * as Contacts from 'expo-contacts';
import { Audio } from 'expo-av';
import * as Notifications from 'expo-notifications';
import * as ImagePicker from 'expo-image-picker';
import { conLimiteDeTiempo } from '../utils/conLimiteDeTiempo';
import { errorLogger } from './errorLogger';

const abrirConfiguracion = () => Linking.openSettings();

const mostrarDialogoPermiso = (
  titulo: string,
  descripcion: string,
  onContinuar: () => void
) => {
  Alert.alert(titulo, descripcion, [
    { text: 'Cancelar', style: 'cancel' },
    { text: 'Continuar', onPress: onContinuar },
  ]);
};

const mostrarDialogoNegado = (permiso: string) => {
  Alert.alert(
    'Permiso necesario',
    `Para usar esta función necesitas activar el permiso de ${permiso} en la configuración de tu dispositivo.`,
    [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Abrir configuración', onPress: abrirConfiguracion },
    ]
  );
};

export const solicitarPermisoMicrofono = async (): Promise<boolean> => {
  // Igual que el bug ya conocido de SecureStore (ver authStore.ts): una
  // llamada a un módulo nativo puede quedarse colgada sin resolver NI
  // rechazar nunca - sin este límite, tocar el botón de micrófono no hacía
  // absolutamente nada (ni diálogo de permiso, ni animación de grabación,
  // ni ningún error visible) porque el await de abajo nunca devolvía nada.
  // Solo se protege esta llamada (getPermissionsAsync) y no
  // requestPermissionsAsync más abajo, porque esa segunda sí espera a que
  // el usuario responda al diálogo del sistema — ponerle un límite corto
  // ahí cortaría una decisión legítima del usuario que solo se está
  // demorando en tocar "Permitir".
  let actual: string;
  try {
    const resultado = await conLimiteDeTiempo(
      Audio.getPermissionsAsync(), 8000, 'Tiempo de espera agotado consultando el permiso de micrófono'
    );
    actual = resultado.status;
  } catch (error) {
    errorLogger.log(error, 'Permisos/solicitarPermisoMicrofono:getPermissionsAsync');
    return false;
  }

  if (actual === 'granted') return true;

  if (actual === 'denied') {
    mostrarDialogoNegado('micrófono');
    return false;
  }

  return new Promise((resolve) => {
    mostrarDialogoPermiso(
      'Permiso de micrófono',
      'CaseritoAI necesita el micrófono para que puedas registrar fiados y pagos por voz. Sin este permiso, solo podrás ingresar datos manualmente.',
      async () => {
        try {
          const { status } = await Audio.requestPermissionsAsync();
          resolve(status === 'granted');
        } catch (error) {
          errorLogger.log(error, 'Permisos/solicitarPermisoMicrofono:requestPermissionsAsync');
          resolve(false);
        }
      }
    );
  });
};

/**
 * [v2] Política de Google Play "Photo and Video Permissions": una app cuyo
 * uso de fotos es ocasional (aquí: subir el logo y los QR de Yape/Plin) NO
 * puede pedir READ_MEDIA_IMAGES; debe usar el selector de fotos del sistema.
 * ImagePicker.launchImageLibraryAsync ya abre ese selector en Android 13+ y
 * un selector equivalente en versiones anteriores, SIN permiso de galería:
 * la app solo recibe la imagen que el usuario elige. Por eso ya no se pide
 * nada aquí (la función se conserva para no tocar a quienes la llaman).
 */
export const solicitarPermisoGaleria = async (): Promise<boolean> => true;

export const solicitarPermisoContactos = async (): Promise<boolean> => {
  const { status: actual } = await Contacts.getPermissionsAsync();
  if (actual === 'granted') return true;

  if (actual === 'denied') {
    mostrarDialogoNegado('contactos');
    return false;
  }

  return new Promise((resolve) => {
    mostrarDialogoPermiso(
      'Permiso de contactos',
      'CaseritoAI accede a tus contactos solo cuando tú lo solicitas para facilitar el registro de clientes. No almacenamos ni enviamos tu lista de contactos.',
      async () => {
        const { status } = await Contacts.requestPermissionsAsync();
        resolve(status === 'granted');
      }
    );
  });
};

export const solicitarPermisoNotificaciones = async (): Promise<boolean> => {
  const { status: actual } = await Notifications.getPermissionsAsync();
  if (actual === 'granted') return true;

  const { status } = await Notifications.requestPermissionsAsync();
  return status === 'granted';
};
