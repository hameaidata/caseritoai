/**
 * [v2.3] Modal de react-native que respeta las barras del sistema.
 *
 * Desde Expo SDK 54 / RN 0.81, Android dibuja la app (y los Modal) de borde a borde:
 * los botones del celular (atrás · inicio · recientes) o la barra de gestos quedan
 * ENCIMA del contenido y tapan los botones de abajo. Este Modal envuelve el contenido
 * de las hojas a pantalla completa (no transparentes) en un SafeAreaView, que deja
 * solo el espacio que de verdad tapan las barras (0 si no tapan nada).
 * Los modales transparentes (avisos centrados, hojas que suben desde abajo) se dejan
 * igual: su contenido maneja su propio margen.
 */
import React from 'react';
import { Modal as RNModal, ModalProps } from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';

export function Modal({ children, ...props }: ModalProps) {
  if (props.transparent) return <RNModal {...props}>{children}</RNModal>;
  return (
    <RNModal {...props}>
      <SafeAreaProvider>
        <SafeAreaView style={{ flex: 1 }} edges={['top', 'bottom']}>
          {children}
        </SafeAreaView>
      </SafeAreaProvider>
    </RNModal>
  );
}
