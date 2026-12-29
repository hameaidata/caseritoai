import { Tabs } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { Colors, moderateScale } from '../../src/theme';

export default function TabLayout() {
  // Reportes solo lo ve el administrador: su tarjeta en Inicio es solo para él y el
  // backend (reportes.py, _solo_admin) es la verificación real.

  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: Colors.primary,
        tabBarInactiveTintColor: Colors.gray400,
        tabBarStyle: {
          borderTopWidth: 1,
          borderTopColor: Colors.border,
          height: moderateScale(58),
          paddingBottom: moderateScale(6),
          paddingTop: moderateScale(4),
          backgroundColor: Colors.white,
        },
        tabBarLabelStyle: {
          fontSize: 10,
          fontWeight: '600',
        },
      }}
    >
      {/* [v2.3] Menú de abajo con 4 pestañas (antes 6, muy cargado): Inicio, Ventas,
          Fiados y Stock. Compras y Reportes siguen disponibles desde las tarjetas de Inicio. */}
      <Tabs.Screen
        name="index"
        options={{
          title: 'Inicio',
          tabBarIcon: ({ color, size }) => <Ionicons name="home" size={size} color={color} />,
        }}
      />
      <Tabs.Screen
        name="ventas"
        options={{
          title: 'Ventas',
          tabBarIcon: ({ color, size }) => <Ionicons name="receipt" size={size} color={color} />,
          tabBarActiveTintColor: Colors.secondary,
        }}
      />
      <Tabs.Screen
        name="clientes"
        options={{
          title: 'Fiados',
          tabBarIcon: ({ color, size }) => <Ionicons name="people" size={size} color={color} />,
        }}
      />
      <Tabs.Screen
        name="inventario"
        options={{
          title: 'Stock',
          tabBarIcon: ({ color, size }) => <Ionicons name="cube" size={size} color={color} />,
          tabBarActiveTintColor: Colors.secondary,
        }}
      />
      <Tabs.Screen
        name="proveedores"
        options={{
          title: 'Compras',
          tabBarIcon: ({ color, size }) => <Ionicons name="storefront" size={size} color={color} />,
          tabBarActiveTintColor: Colors.warning,
          href: null,   // [v2.3] se entra desde Inicio → Compras
        }}
      />
      <Tabs.Screen
        name="reportes"
        options={{
          title: 'Reportes',
          tabBarIcon: ({ color, size }) => <Ionicons name="bar-chart" size={size} color={color} />,
          href: null,   // [v2.3] se entra desde Inicio → Reportes (solo el administrador)
        }}
      />
    </Tabs>
  );
}
