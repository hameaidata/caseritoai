/**
 * [v2.2] Avisos flotantes (toasts) legibles en cualquier pantalla:
 * - el texto ya no se corta en 1 línea: el título usa hasta 3 y el detalle hasta 6;
 * - el ancho se adapta al celular (92 %, máximo 520) y el alto crece con el texto;
 * - los mensajes largos se quedan más tiempo en pantalla (se pueden cerrar tocándolos).
 */
import React from 'react';
import { Dimensions } from 'react-native';
import Toast, { BaseToast, ToastConfig, ToastShowParams } from 'react-native-toast-message';

import { Colors } from '../theme';

const ancho = () => Math.min(Dimensions.get('window').width * 0.92, 520);

const base = (color: string) => ({
  style: { height: undefined, minHeight: 56, width: ancho(), borderLeftColor: color, borderLeftWidth: 6, paddingVertical: 10 },
  contentContainerStyle: { paddingHorizontal: 12 },
  text1Style: { fontSize: 15, fontWeight: '700' as const, color: Colors.textPrimary },
  text2Style: { fontSize: 13, color: Colors.textSecondary, lineHeight: 18 },
  text1NumberOfLines: 3,
  text2NumberOfLines: 6,
});

export const toastConfig: ToastConfig = {
  success: (p) => <BaseToast {...p} {...base(Colors.primary)} />,
  error: (p) => <BaseToast {...p} {...base(Colors.danger)} />,
  info: (p) => <BaseToast {...p} {...base(Colors.warning)} />,
};

/** Tiempo en pantalla según lo largo del mensaje: 3.5 s a 9 s. */
let instalado = false;
export function instalarToastLegible() {
  if (instalado) return;
  instalado = true;
  const original = Toast.show.bind(Toast);
  (Toast as any).show = (params: ToastShowParams) => {
    const largo = `${params.text1 ?? ''} ${params.text2 ?? ''}`.length;
    const tiempo = Math.min(9000, Math.max(3500, 2500 + largo * 55));
    original({ visibilityTime: tiempo, onPress: () => Toast.hide(), ...params });
  };
}
