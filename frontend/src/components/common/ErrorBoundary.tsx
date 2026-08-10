import React from 'react';
import { View, Text, StyleSheet, TouchableOpacity } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { Colors, Typography, Spacing, Radius } from '../../theme';
import { errorLogger } from '../../services/errorLogger';

interface Props {
  children: React.ReactNode;
  // Texto que identifica dónde se usó este boundary — queda guardado en el
  // log de errores (ver Soporte) para saber qué pantalla/sección reventó.
  contexto: string;
  // Se llama además de mostrar la tarjeta de error, útil para resetear
  // estado del padre (ej. volver a un tab que sí funciona).
  onError?: () => void;
}

interface State {
  error: Error | null;
}

/**
 * Red de seguridad genérica para evitar que un error de render (ej. un
 * campo inesperado del backend, un .map() sobre algo que no es array)
 * tumbe TODA la app. En un build de producción, React Native NO muestra
 * pantalla roja como en desarrollo — sin un boundary, cualquier excepción
 * durante el render cierra la app directamente. Con esto, se ve una
 * tarjeta de error y se puede reintentar, y el error queda registrado en
 * errorLogger (visible en Soporte) para poder diagnosticarlo después.
 */
export class ErrorBoundary extends React.Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    errorLogger.log(error, `ErrorBoundary:${this.props.contexto}`);
    if (__DEV__) {
      console.error(`[ErrorBoundary:${this.props.contexto}]`, error, info.componentStack);
    }
  }

  reintentar = () => {
    this.setState({ error: null });
    this.props.onError?.();
  };

  render() {
    if (this.state.error) {
      return (
        <View style={styles.box}>
          <Ionicons name="warning-outline" size={32} color={Colors.danger} />
          <Text style={styles.titulo}>No se pudo mostrar esta sección</Text>
          <Text style={styles.detalle}>{this.state.error.message}</Text>
          <TouchableOpacity style={styles.btn} onPress={this.reintentar}>
            <Text style={styles.btnTxt}>Reintentar</Text>
          </TouchableOpacity>
        </View>
      );
    }
    return this.props.children;
  }
}

const styles = StyleSheet.create({
  box: {
    alignItems: 'center', gap: Spacing.sm, padding: Spacing.xl,
    backgroundColor: Colors.dangerLight, borderRadius: Radius.lg,
  },
  titulo: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.danger, textAlign: 'center' },
  detalle: { fontSize: Typography.xs, color: Colors.danger, textAlign: 'center' },
  btn: { marginTop: Spacing.xs, paddingHorizontal: Spacing.lg, paddingVertical: Spacing.sm, backgroundColor: Colors.danger, borderRadius: Radius.md },
  btnTxt: { color: Colors.white, fontWeight: Typography.semibold },
});
