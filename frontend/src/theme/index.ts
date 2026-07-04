import { Dimensions } from 'react-native';

const { width, height } = Dimensions.get('window');

// Escala responsive basada en iPhone 6 (375px) como base
export const scale = (size: number) => (width / 375) * size;
export const verticalScale = (size: number) => (height / 667) * size;
export const moderateScale = (size: number, factor = 0.5) =>
  size + (scale(size) - size) * factor;

export const Colors = {
  // Primarios — paleta sobria y apagada ("banca profesional"): tonos
  // profundos y desaturados en vez de colores vivos de fintech genérico.
  // El color se reserva para lo que importa (montos, alertas, estado).
  primary: '#2C4257',      // Azul pizarra profundo — marca / navegación
  primaryDark: '#1E2E3D',
  primaryLight: '#E7EBEE',
  secondary: '#3F6F56',    // Verde bosque apagado (pagos/positivo)
  secondaryLight: '#E5EDE8',
  danger: '#A34444',       // Rojo ladrillo apagado (deuda/negativo)
  dangerLight: '#F1E5E5',
  warning: '#A97A35',      // Ocre/tierra (alertas)
  warningLight: '#F3ECDE',

  // Neutros
  white: '#FFFFFF',
  black: '#0F172A',
  gray50: '#F8FAFC',
  gray100: '#F1F5F9',
  gray200: '#E2E8F0',
  gray300: '#CBD5E1',
  gray400: '#94A3B8',
  gray500: '#64748B',
  gray600: '#475569',
  gray700: '#334155',
  gray800: '#1E293B',
  gray900: '#0F172A',

  // Fondos — ligeramente cálidos para acompañar la paleta terrosa
  background: '#FAFAF9',
  surface: '#FFFFFF',
  border: '#E5E3DF',

  // Texto
  textPrimary: '#0F172A',
  textSecondary: '#64748B',
  textDisabled: '#94A3B8',
  textInverse: '#FFFFFF',
};

export const Typography = {
  // Tamaños responsive
  xs: moderateScale(11),
  sm: moderateScale(13),
  base: moderateScale(15),
  md: moderateScale(16),
  lg: moderateScale(18),
  xl: moderateScale(20),
  '2xl': moderateScale(24),
  '3xl': moderateScale(28),
  '4xl': moderateScale(32),

  // Pesos
  regular: '400' as const,
  medium: '500' as const,
  semibold: '600' as const,
  bold: '700' as const,
  extrabold: '800' as const,
};

export const Spacing = {
  xs: scale(4),
  sm: scale(8),
  md: scale(12),
  base: scale(16),
  lg: scale(20),
  xl: scale(24),
  '2xl': scale(32),
  '3xl': scale(40),
  '4xl': scale(48),
};

// Esquinas más estructuradas y menos "burbuja" que antes — se ve más serio
// sin dejar de ser amigable. full se mantiene para píldoras/avatares.
export const Radius = {
  sm: 6,
  md: 8,
  lg: 12,
  xl: 14,
  full: 9999,
};

// Sombras suaves y difusas en vez de marcadas — look más premium/sobrio.
export const Shadow = {
  sm: {
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.04,
    shadowRadius: 4,
    elevation: 1,
  },
  md: {
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.06,
    shadowRadius: 10,
    elevation: 3,
  },
  lg: {
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 6 },
    shadowOpacity: 0.10,
    shadowRadius: 20,
    elevation: 6,
  },
};
