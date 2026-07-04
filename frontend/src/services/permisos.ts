import { Alert, Linking } from 'react-native';
import * as Contacts from 'expo-contacts';
import { Audio } from 'expo-av';
import * as Notifications from 'expo-notifications';
import * as ImagePicker from 'expo-image-picker';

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
  const { status: actual } = await Audio.getPermissionsAsync();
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
        const { status } = await Audio.requestPermissionsAsync();
        resolve(status === 'granted');
      }
    );
  });
};

export const solicitarPermisoGaleria = async (): Promise<boolean> => {
  const actual = await ImagePicker.getMediaLibraryPermissionsAsync();
  if (actual.granted) return true;

  // Android, tras la primera negativa, ya no vuelve a mostrar el diálogo del
  // sistema al pedirlo de nuevo — hay que mandar al usuario a Configuración.
  if (!actual.canAskAgain) {
    mostrarDialogoNegado('galería de fotos');
    return false;
  }

  const { status } = await ImagePicker.requestMediaLibraryPermissionsAsync();
  if (status === 'granted') return true;

  mostrarDialogoNegado('galería de fotos');
  return false;
};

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
  if (actual.status === 'granted') return true;

  const { status } = await Notifications.requestPermissionsAsync();
  return status === 'granted';
};
