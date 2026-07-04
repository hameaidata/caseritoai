import { View, ActivityIndicator } from 'react-native';
import { Colors } from '../src/theme';

// El AuthGuard en _layout.tsx maneja la redirección automáticamente.
// Esta pantalla solo muestra el splash mientras carga.
export default function Index() {
  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: Colors.primary }}>
      <ActivityIndicator color={Colors.white} size="large" />
    </View>
  );
}
