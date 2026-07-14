import React, { memo } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity, Linking, Alert, Image,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../src/theme';
import { useAuthStore } from '../src/store/authStore';

const VERSION = '1.0.0';
const SOPORTE_WS = '51975682160';
const EMAIL_SOPORTE = 'info@hameraidata.com';
const SITIO_WEB = 'https://hameraidata.com/';
const LINKEDIN = 'https://www.linkedin.com/company/hamer-ai-data';

const POLITICA_PRIVACIDAD = `POLÍTICA DE PRIVACIDAD — CaseritoAI
Desarrollado por hamer ai & data
Última actualización: junio 2025

1. DATOS QUE RECOPILAMOS
• Datos de registro: nombre, correo electrónico y nombre del negocio.
• Datos operativos: clientes, proveedores y movimientos que tú ingresas.
• Datos de voz: grabaciones de audio procesadas en tiempo real para interpretar montos y descripciones. No almacenamos grabaciones de audio.

2. CÓMO USAMOS TUS DATOS
• Para operar la app y sincronizar tus registros en la nube.
• Para enviarte notificaciones de recordatorio de deuda (solo si activas este permiso).
• Para mejorar la precisión del reconocimiento de voz.
Nunca vendemos ni compartimos tus datos con terceros con fines publicitarios.

3. PERMISOS QUE SOLICITAMOS
• Micrófono: para registrar fiados y pagos por voz. Opcional.
• Contactos: para importar nombre y número al crear clientes. Solo cuando tú lo solicitas. No leemos ni almacenamos tu lista de contactos.
• Notificaciones: para recordatorios de deuda. Opcional.

4. ALMACENAMIENTO Y SEGURIDAD
Todos los datos se almacenan en servidores seguros. La app no guarda información sensible en el dispositivo. Los tokens de sesión se protegen con Android Keystore.

5. TUS DERECHOS
Puedes solicitar la eliminación total de tus datos escribiendo a ${EMAIL_SOPORTE}.

6. CONTACTO
hamer ai & data — ${EMAIL_SOPORTE} — +${SOPORTE_WS}`;

const TERMINOS = `TÉRMINOS Y CONDICIONES — CaseritoAI
Desarrollado por hamer ai & data

1. USO PERMITIDO
CaseritoAI es una herramienta de gestión para pequeños negocios. El usuario es responsable de la exactitud de los datos ingresados.

2. SUSCRIPCIÓN
• Periodo de prueba: 14 días con 10 operaciones diarias.
• Plan Pro: S/29.00/mes con operaciones ilimitadas.
• Los pagos se procesan a través de Culqi y no son reembolsables salvo falla técnica comprobada.

3. LIMITACIONES
El servicio depende de conexión a internet. hamer ai & data no es responsable por pérdida de datos causada por falta de conectividad o fuerza mayor.

4. PROPIEDAD INTELECTUAL
La app, su código y diseño son propiedad exclusiva de hamer ai & data.

5. CONTACTO
Para consultas: ${EMAIL_SOPORTE} o WhatsApp +${SOPORTE_WS}`;

const Seccion = memo(({ titulo, icono, color, onPress }: {
  titulo: string; icono: string; color: string; onPress: () => void;
}) => (
  <TouchableOpacity style={styles.seccionCard} onPress={onPress} activeOpacity={0.7}>
    <View style={[styles.seccionIcon, { backgroundColor: color + '20' }]}>
      <Ionicons name={icono as any} size={moderateScale(22)} color={color} />
    </View>
    <Text style={styles.seccionTitulo}>{titulo}</Text>
    <Ionicons name="chevron-forward" size={moderateScale(18)} color={Colors.gray400} />
  </TouchableOpacity>
));

export default function AcercaScreen() {
  const router = useRouter();
  const usuario = useAuthStore((s) => s.usuario);

  const abrirPolitica = (titulo: string, texto: string) => {
    Alert.alert(titulo, texto, [{ text: 'Cerrar' }]);
  };

  const contactarSoporte = async () => {
    const url = `whatsapp://send?phone=${SOPORTE_WS}&text=${encodeURIComponent('Hola, necesito soporte con CaseritoAI.')}`;
    const puede = await Linking.canOpenURL(url);
    if (puede) {
      Linking.openURL(url);
    } else {
      Linking.openURL(`tel:+${SOPORTE_WS}`);
    }
  };

  const abrirEmail = () => Linking.openURL(`mailto:${EMAIL_SOPORTE}?subject=Soporte CaseritoAI`);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}>
          <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>Acerca de</Text>
        <View style={{ width: moderateScale(22) }} />
      </View>

      <ScrollView contentContainerStyle={styles.scroll} showsVerticalScrollIndicator={false}>

        {/* Logo / App info */}
        <View style={styles.appInfo}>
          <Image
            source={require('../assets/icon.png')}
            style={styles.logoBox}
            resizeMode="contain"
          />
          <Text style={styles.appNombre}>CaseritoAI</Text>
          <Text style={styles.appVersion}>Versión {VERSION}</Text>
          <Text style={styles.empresa}>Desarrollado por Hamer AI & Data</Text>
        </View>

        {/* Empresa desarrolladora */}
        <Text style={styles.grupoTitulo}>Hamer AI & Data</Text>
        <View style={styles.grupo}>
          <Seccion
            titulo="Sitio web"
            icono="globe-outline"
            color={Colors.primary}
            onPress={() => Linking.openURL(SITIO_WEB)}
          />
          <Seccion
            titulo="LinkedIn"
            icono="logo-linkedin"
            color="#0A66C2"
            onPress={() => Linking.openURL(LINKEDIN)}
          />
        </View>

        {/* Soporte */}
        <Text style={styles.grupoTitulo}>Soporte</Text>
        <View style={styles.grupo}>
          <Seccion
            titulo="WhatsApp: +975 682 160"
            icono="logo-whatsapp"
            color="#25D366"
            onPress={contactarSoporte}
          />
          <Seccion
            titulo={EMAIL_SOPORTE}
            icono="mail-outline"
            color={Colors.primary}
            onPress={abrirEmail}
          />
          <Seccion
            titulo="Ver logs de error"
            icono="bug-outline"
            color={Colors.warning}
            onPress={() => router.push('/soporte')}
          />
        </View>

        {/* Solo visible para el dueño de la plataforma, nunca para un admin de negocio cliente */}
        {usuario?.es_superadmin && (
          <>
            <Text style={styles.grupoTitulo}>Plataforma</Text>
            <View style={styles.grupo}>
              <Seccion
                titulo="Configuración del sistema"
                icono="settings-outline"
                color={Colors.textSecondary}
                onPress={() => router.push('/sistema')}
              />
              <Seccion
                titulo="Negocios y pagos"
                icono="business-outline"
                color={Colors.textSecondary}
                onPress={() => router.push('/negocios')}
              />
            </View>
          </>
        )}

        {/* Legal */}
        <Text style={styles.grupoTitulo}>Legal</Text>
        <View style={styles.grupo}>
          <Seccion
            titulo="Política de privacidad"
            icono="shield-checkmark-outline"
            color={Colors.primary}
            onPress={() => abrirPolitica('Política de privacidad', POLITICA_PRIVACIDAD)}
          />
          <Seccion
            titulo="Términos y condiciones"
            icono="document-text-outline"
            color={Colors.secondary}
            onPress={() => abrirPolitica('Términos y condiciones', TERMINOS)}
          />
        </View>

        <Text style={styles.copyright}>
          © 2026 Hamer AI & Data{'\n'}Todos los derechos reservados
        </Text>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: Spacing.base, paddingVertical: Spacing.md,
  },
  headerTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  scroll: { padding: Spacing.base, paddingBottom: Spacing['4xl'] },
  appInfo: { alignItems: 'center', paddingVertical: Spacing.xl, gap: Spacing.xs },
  logoBox: {
    width: moderateScale(72), height: moderateScale(72), borderRadius: Radius.xl,
    marginBottom: Spacing.sm, ...Shadow.md,
  },
  appNombre: { fontSize: Typography['2xl'], fontWeight: Typography.extrabold, color: Colors.textPrimary },
  appVersion: { fontSize: Typography.sm, color: Colors.textSecondary },
  empresa: { fontSize: Typography.sm, color: Colors.primary, fontWeight: Typography.medium },
  grupoTitulo: {
    fontSize: Typography.xs, fontWeight: Typography.semibold,
    color: Colors.textSecondary, textTransform: 'uppercase',
    letterSpacing: 1, marginTop: Spacing.xl, marginBottom: Spacing.sm,
  },
  grupo: {
    backgroundColor: Colors.white, borderRadius: Radius.xl,
    borderWidth: 1, borderColor: Colors.border, overflow: 'hidden', ...Shadow.sm,
  },
  seccionCard: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.md,
    padding: Spacing.base,
    borderBottomWidth: 1, borderBottomColor: Colors.border,
  },
  seccionIcon: { width: moderateScale(36), height: moderateScale(36), borderRadius: Radius.md, alignItems: 'center', justifyContent: 'center' },
  seccionTitulo: { flex: 1, fontSize: Typography.base, color: Colors.textPrimary, fontWeight: Typography.medium },
  copyright: { textAlign: 'center', fontSize: Typography.xs, color: Colors.gray400, marginTop: Spacing.xl, lineHeight: 18 },
});
