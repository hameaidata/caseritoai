import { Tabs } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { Colors, moderateScale } from '../../src/theme';
import { useAuthStore } from '../../src/store/authStore';

export default function TabLayout() {
  // Pedido explícito: Reportes solo lo ve el administrador de CADA negocio
  // (usuario.es_admin) — un empleado/vendedor del mismo negocio no debe ver
  // ni siquiera el ícono de la pestaña. `href: null` es la forma soportada
  // por Expo Router para ocultar un Tabs.Screen del tab bar Y bloquear la
  // navegación directa a esa ruta (no solo esconder el ícono). El backend
  // (reportes.py, _solo_admin) es la verificación real — esto es UX, no
  // seguridad: sin el chequeo del backend, un empleado podría igual llamar
  // a la API a mano.
  const usuario = useAuthStore((s) => s.usuario);
  const esAdminDelNegocio = !!usuario?.es_admin;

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
      <Tabs.Screen
        name="index"
        options={{
          title: 'Inicio',
          tabBarIcon: ({ color, size }) => <Ionicons name="home" size={size} color={color} />,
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
        name="ventas"
        options={{
          title: 'Ventas',
          tabBarIcon: ({ color, size }) => <Ionicons name="receipt" size={size} color={color} />,
          tabBarActiveTintColor: Colors.secondary,
        }}
      />
      <Tabs.Screen
        name="proveedores"
        options={{
          title: 'Compras',
          tabBarIcon: ({ color, size }) => <Ionicons name="storefront" size={size} color={color} />,
          tabBarActiveTintColor: Colors.warning,
        }}
      />
      <Tabs.Screen
        name="reportes"
        options={{
          title: 'Reportes',
          tabBarIcon: ({ color, size }) => <Ionicons name="bar-chart" size={size} color={color} />,
          href: esAdminDelNegocio ? undefined : null,
        }}
      />
    </Tabs>
  );
}
