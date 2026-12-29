import React, { useState, useEffect } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity, ActivityIndicator, Alert, TextInput, Image, Switch,
} from 'react-native';
import { Modal } from '../src/components/common/Modal';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import * as ImagePicker from 'expo-image-picker';
import Toast from 'react-native-toast-message';

import { adminApi, negocioApi, comprasApi } from '../src/services/api';
import { useAuthStore } from '../src/store/authStore';
import { solicitarPermisoGaleria } from '../src/services/permisos';
import { Card } from '../src/components/common/Card';
import { Button } from '../src/components/common/Button';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../src/theme';
import { mensajeErrorApi } from '../src/utils/mensajeErrorApi';

// ─────────────────────────────────────────────────────────────────────────────
// PALETA DE COLORES predefinida
// ─────────────────────────────────────────────────────────────────────────────
const PALETA_COLORES = [
  { hex: '#3B82F6', nombre: 'Azul' },
  { hex: '#6366F1', nombre: 'Índigo' },
  { hex: '#8B5CF6', nombre: 'Violeta' },
  { hex: '#EC4899', nombre: 'Rosa' },
  { hex: '#EF4444', nombre: 'Rojo' },
  { hex: '#F97316', nombre: 'Naranja' },
  { hex: '#EAB308', nombre: 'Amarillo' },
  { hex: '#22C55E', nombre: 'Verde' },
  { hex: '#14B8A6', nombre: 'Teal' },
  { hex: '#06B6D4', nombre: 'Cian' },
  { hex: '#64748B', nombre: 'Gris' },
  { hex: '#0F172A', nombre: 'Negro' },
];

// ─────────────────────────────────────────────────────────────────────────────
// MODAL CAMBIAR CONTRASEÑA
// ─────────────────────────────────────────────────────────────────────────────
function ModalCambiarPassword({ usuario, onClose, onSuccess }: {
  usuario: any; onClose: () => void; onSuccess: () => void;
}) {
  const [pass, setPass] = useState('');
  const [passConfirm, setPassConfirm] = useState('');
  const [showPass, setShowPass] = useState(false);
  const [loading, setLoading] = useState(false);

  const handleGuardar = async () => {
    if (pass.length < 6) { Toast.show({ type: 'error', text1: 'Mínimo 6 caracteres' }); return; }
    if (pass !== passConfirm) { Toast.show({ type: 'error', text1: 'Las contraseñas no coinciden' }); return; }
    Alert.alert(
      'Cambiar contraseña',
      `¿Cambiar la contraseña de ${usuario.nombre}?\nSe cerrarán todas sus sesiones activas.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Confirmar', style: 'destructive',
          onPress: async () => {
            setLoading(true);
            try {
              await adminApi.cambiarPasswordUsuario(usuario.id, pass);
              Toast.show({ type: 'success', text1: 'Contraseña cambiada', text2: `${usuario.nombre} deberá volver a iniciar sesión` });
              onSuccess(); onClose();
            } catch (e: any) {
              Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al cambiar contraseña') });
            } finally { setLoading(false); }
          },
        },
      ]
    );
  };

  return (
    <Modal visible animationType="slide" presentationStyle="formSheet" onRequestClose={onClose}>
      <SafeAreaView style={mStyles.safe} edges={['top']}>
        <View style={mStyles.header}>
          <TouchableOpacity onPress={onClose}><Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} /></TouchableOpacity>
          <Text style={mStyles.title}>Cambiar contraseña</Text>
          <View style={{ width: moderateScale(24) }} />
        </View>
        <ScrollView contentContainerStyle={mStyles.body} keyboardShouldPersistTaps="handled">
          <View style={mStyles.avatarRow}>
            <View style={mStyles.avatar}><Text style={mStyles.avatarText}>{usuario.nombre.charAt(0).toUpperCase()}</Text></View>
            <View>
              <Text style={mStyles.userName}>{usuario.nombre}</Text>
              <Text style={mStyles.userEmail}>{usuario.email}</Text>
              <Text style={mStyles.userBadge}>{usuario.es_admin ? 'Administrador' : 'Usuario'}</Text>
            </View>
          </View>
          <View style={mStyles.avisoCard}>
            <Ionicons name="warning-outline" size={moderateScale(16)} color={Colors.warning} />
            <Text style={mStyles.avisoText}>Al cambiar la contraseña, todos los dispositivos de este usuario deberán volver a iniciar sesión.</Text>
          </View>
          <Text style={mStyles.label}>Nueva contraseña</Text>
          <View style={mStyles.inputRow}>
            <TextInput style={mStyles.input} value={pass} onChangeText={setPass} placeholder="Mínimo 6 caracteres" placeholderTextColor={Colors.gray400} secureTextEntry={!showPass} />
            <TouchableOpacity onPress={() => setShowPass(v => !v)} style={mStyles.eyeBtn}>
              <Ionicons name={showPass ? 'eye-off' : 'eye'} size={moderateScale(18)} color={Colors.textSecondary} />
            </TouchableOpacity>
          </View>
          <Text style={mStyles.label}>Confirmar contraseña</Text>
          <TextInput style={[mStyles.input, passConfirm.length > 0 && pass !== passConfirm && { borderColor: Colors.danger }]} value={passConfirm} onChangeText={setPassConfirm} placeholder="Repite la contraseña" placeholderTextColor={Colors.gray400} secureTextEntry={!showPass} />
          {passConfirm.length > 0 && pass !== passConfirm && <Text style={mStyles.errorText}>Las contraseñas no coinciden</Text>}
          <View style={{ height: Spacing.xl }} />
          <Button title="Cambiar contraseña" onPress={handleGuardar} loading={loading} fullWidth size="lg" />
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// MODAL CREAR USUARIO
// ─────────────────────────────────────────────────────────────────────────────
function ModalCrearUsuario({ onClose, onSuccess }: { onClose: () => void; onSuccess: () => void }) {
  const [nombre, setNombre] = useState('');
  const [email, setEmail] = useState('');
  const [pass, setPass] = useState('');
  const [loading, setLoading] = useState(false);

  const handleCrear = async () => {
    if (!nombre.trim() || !email.trim() || !pass) { Toast.show({ type: 'error', text1: 'Completa todos los campos' }); return; }
    if (pass.length < 6) { Toast.show({ type: 'error', text1: 'La contraseña debe tener al menos 6 caracteres' }); return; }
    setLoading(true);
    try {
      await adminApi.crearUsuario({ nombre: nombre.trim(), email: email.trim().toLowerCase(), password: pass, es_admin: false });
      Toast.show({ type: 'success', text1: 'Usuario creado', text2: `${nombre} ya puede iniciar sesión` });
      onSuccess(); onClose();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al crear usuario') });
    } finally { setLoading(false); }
  };

  return (
    <Modal visible animationType="slide" presentationStyle="formSheet" onRequestClose={onClose}>
      <SafeAreaView style={mStyles.safe} edges={['top']}>
        <View style={mStyles.header}>
          <TouchableOpacity onPress={onClose}><Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} /></TouchableOpacity>
          <Text style={mStyles.title}>Nuevo empleado</Text>
          <View style={{ width: moderateScale(24) }} />
        </View>
        <ScrollView contentContainerStyle={mStyles.body} keyboardShouldPersistTaps="handled">
          <View style={mStyles.infoBox}>
            <Ionicons name="information-circle-outline" size={moderateScale(16)} color={Colors.primary} />
            <Text style={mStyles.infoText}>El empleado verá clientes, proveedores y reportes del negocio. Solo el administrador gestiona usuarios, suscripción y personalización.</Text>
          </View>
          <Text style={mStyles.label}>Nombre completo *</Text>
          <TextInput style={mStyles.input} value={nombre} onChangeText={setNombre} placeholder="Nombre del empleado" placeholderTextColor={Colors.gray400} autoCapitalize="words" />
          <Text style={mStyles.label}>Email *</Text>
          <TextInput style={mStyles.input} value={email} onChangeText={setEmail} placeholder="correo@ejemplo.com" placeholderTextColor={Colors.gray400} keyboardType="email-address" autoCapitalize="none" />
          <Text style={mStyles.label}>Contraseña *</Text>
          <TextInput style={mStyles.input} value={pass} onChangeText={setPass} placeholder="Mínimo 6 caracteres" placeholderTextColor={Colors.gray400} secureTextEntry />
          <View style={{ height: Spacing.xl }} />
          <Button title="Crear empleado" onPress={handleCrear} loading={loading} fullWidth size="lg" />
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// TAB COBRO QR (Yape / Plin)
// ─────────────────────────────────────────────────────────────────────────────
function TabCobroQR() {
  const { personalizacion, recargarPersonalizacion } = useAuthStore();
  const [yapeQR, setYapeQR] = useState<string | null>(personalizacion.yape_qr_base64);
  const [plinQR, setPlinQR] = useState<string | null>(personalizacion.plin_qr_base64);
  const [loadingYape, setLoadingYape] = useState(false);
  const [loadingPlin, setLoadingPlin] = useState(false);

  useEffect(() => {
    setYapeQR(personalizacion.yape_qr_base64);
    setPlinQR(personalizacion.plin_qr_base64);
  }, [personalizacion]);

  const elegirQR = async (tipo: 'yape' | 'plin') => {
    const concedido = await solicitarPermisoGaleria();
    if (!concedido) return;
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'], // [v2] SDK 54: MediaTypeOptions quedó obsoleto
      allowsEditing: false,
      quality: 0.9,
      base64: true,
    });
    if (!result.canceled && result.assets[0].base64) {
      if (tipo === 'yape') setYapeQR(result.assets[0].base64);
      else setPlinQR(result.assets[0].base64);
    }
  };

  const guardar = async (tipo: 'yape' | 'plin') => {
    const set = tipo === 'yape' ? setLoadingYape : setLoadingPlin;
    const val = tipo === 'yape' ? yapeQR : plinQR;
    set(true);
    try {
      await negocioApi.actualizarPersonalizacion(
        tipo === 'yape' ? { yape_qr_base64: val } : { plin_qr_base64: val }
      );
      await recargarPersonalizacion();
      Toast.show({ type: 'success', text1: `QR de ${tipo === 'yape' ? 'Yape' : 'Plin'} ${val ? 'guardado' : 'eliminado'}` });
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al guardar') });
    } finally { set(false); }
  };

  const eliminar = (tipo: 'yape' | 'plin') => {
    Alert.alert(
      `Eliminar QR ${tipo === 'yape' ? 'Yape' : 'Plin'}`,
      '¿Quitar el código QR? El vendedor deberá mostrarlo manualmente.',
      [
        { text: 'Cancelar', style: 'cancel' },
        { text: 'Eliminar', style: 'destructive', onPress: () => {
          if (tipo === 'yape') setYapeQR(null);
          else setPlinQR(null);
        }},
      ]
    );
  };

  return (
    <View style={{ gap: Spacing.base }}>

      <Card style={{ gap: Spacing.sm }}>
        <Ionicons name="information-circle-outline" size={moderateScale(18)} color={Colors.primary} />
        <Text style={pStyles.secSub}>
          Sube aquí el QR de tu cuenta Yape o Plin. Al registrar una venta con ese método, se mostrará automáticamente para que el cliente escanee.
        </Text>
      </Card>

      {/* Yape QR */}
      <Card style={{ gap: Spacing.md }}>
        <View style={[qrStyles.header, { borderLeftColor: '#7C3AED' }]}>
          <Ionicons name="qr-code" size={moderateScale(20)} color="#7C3AED" />
          <Text style={[pStyles.secLabel, { color: '#7C3AED' }]}>QR Yape</Text>
          {yapeQR && (
            <View style={[qrStyles.activeBadge, { backgroundColor: '#7C3AED20' }]}>
              <Text style={[qrStyles.activeBadgeText, { color: '#7C3AED' }]}>Activo</Text>
            </View>
          )}
        </View>

        <View style={qrStyles.row}>
          {yapeQR ? (
            <Image source={{ uri: `data:image/png;base64,${yapeQR}` }} style={qrStyles.preview} resizeMode="contain" />
          ) : (
            <View style={[qrStyles.preview, qrStyles.empty]}>
              <Ionicons name="qr-code-outline" size={moderateScale(36)} color={Colors.gray300} />
              <Text style={qrStyles.emptyText}>Sin QR</Text>
            </View>
          )}
          <View style={{ flex: 1, gap: Spacing.sm }}>
            <TouchableOpacity style={[pStyles.logoBtn, { borderColor: '#7C3AED' }]} onPress={() => elegirQR('yape')}>
              <Ionicons name="cloud-upload-outline" size={moderateScale(16)} color="#7C3AED" />
              <Text style={[pStyles.logoBtnText, { color: '#7C3AED' }]}>{yapeQR ? 'Cambiar QR' : 'Subir QR'}</Text>
            </TouchableOpacity>
            {yapeQR && (
              <TouchableOpacity style={[pStyles.logoBtn, { borderColor: Colors.danger }]} onPress={() => eliminar('yape')}>
                <Ionicons name="trash-outline" size={moderateScale(16)} color={Colors.danger} />
                <Text style={[pStyles.logoBtnText, { color: Colors.danger }]}>Quitar</Text>
              </TouchableOpacity>
            )}
          </View>
        </View>

        <Button title="Guardar QR Yape" onPress={() => guardar('yape')} loading={loadingYape} fullWidth size="md" />
      </Card>

      {/* Plin QR */}
      <Card style={{ gap: Spacing.md }}>
        <View style={[qrStyles.header, { borderLeftColor: '#0EA5E9' }]}>
          <Ionicons name="qr-code" size={moderateScale(20)} color="#0EA5E9" />
          <Text style={[pStyles.secLabel, { color: '#0EA5E9' }]}>QR Plin</Text>
          {plinQR && (
            <View style={[qrStyles.activeBadge, { backgroundColor: '#0EA5E920' }]}>
              <Text style={[qrStyles.activeBadgeText, { color: '#0EA5E9' }]}>Activo</Text>
            </View>
          )}
        </View>

        <View style={qrStyles.row}>
          {plinQR ? (
            <Image source={{ uri: `data:image/png;base64,${plinQR}` }} style={qrStyles.preview} resizeMode="contain" />
          ) : (
            <View style={[qrStyles.preview, qrStyles.empty]}>
              <Ionicons name="qr-code-outline" size={moderateScale(36)} color={Colors.gray300} />
              <Text style={qrStyles.emptyText}>Sin QR</Text>
            </View>
          )}
          <View style={{ flex: 1, gap: Spacing.sm }}>
            <TouchableOpacity style={[pStyles.logoBtn, { borderColor: '#0EA5E9' }]} onPress={() => elegirQR('plin')}>
              <Ionicons name="cloud-upload-outline" size={moderateScale(16)} color="#0EA5E9" />
              <Text style={[pStyles.logoBtnText, { color: '#0EA5E9' }]}>{plinQR ? 'Cambiar QR' : 'Subir QR'}</Text>
            </TouchableOpacity>
            {plinQR && (
              <TouchableOpacity style={[pStyles.logoBtn, { borderColor: Colors.danger }]} onPress={() => eliminar('plin')}>
                <Ionicons name="trash-outline" size={moderateScale(16)} color={Colors.danger} />
                <Text style={[pStyles.logoBtnText, { color: Colors.danger }]}>Quitar</Text>
              </TouchableOpacity>
            )}
          </View>
        </View>

        <Button title="Guardar QR Plin" onPress={() => guardar('plin')} loading={loadingPlin} fullWidth size="md" />
      </Card>
    </View>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// TAB PERSONALIZACIÓN
// ─────────────────────────────────────────────────────────────────────────────
function TabPersonalizacion() {
  const { personalizacion, recargarPersonalizacion } = useAuthStore();
  const [colorPrimario, setColorPrimario] = useState<string>(personalizacion.color_primario || '#3B82F6');
  const [logo, setLogo] = useState<string | null>(personalizacion.logo_base64);
  const [loading, setLoading] = useState(false);
  const [logoLoading, setLogoLoading] = useState(false);

  useEffect(() => {
    setColorPrimario(personalizacion.color_primario || '#3B82F6');
    setLogo(personalizacion.logo_base64);
  }, [personalizacion]);

  const elegirLogo = async () => {
    const concedido = await solicitarPermisoGaleria();
    if (!concedido) return;
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'], // [v2] SDK 54: MediaTypeOptions quedó obsoleto
      allowsEditing: true,
      aspect: [1, 1],
      quality: 0.5,        // comprimir al 50% para que no sea muy grande en la DB
      base64: true,
    });
    if (!result.canceled && result.assets[0].base64) {
      setLogo(result.assets[0].base64);
    }
  };

  const guardarColores = async () => {
    setLoading(true);
    try {
      await negocioApi.actualizarPersonalizacion({ color_primario: colorPrimario });
      await recargarPersonalizacion();
      Toast.show({ type: 'success', text1: 'Color actualizado' });
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al guardar') });
    } finally { setLoading(false); }
  };

  const guardarLogo = async () => {
    setLogoLoading(true);
    try {
      await negocioApi.actualizarPersonalizacion({ logo_base64: logo });
      await recargarPersonalizacion();
      Toast.show({ type: 'success', text1: logo ? 'Logo actualizado' : 'Logo eliminado' });
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al guardar logo') });
    } finally { setLogoLoading(false); }
  };

  const eliminarLogo = () => {
    Alert.alert('Eliminar logo', '¿Quitar el logo del negocio?', [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Eliminar', style: 'destructive', onPress: () => setLogo(null) },
    ]);
  };

  return (
    <View style={{ gap: Spacing.base }}>

      {/* Preview */}
      <Card style={pStyles.previewCard}>
        <Text style={pStyles.secLabel}>Vista previa del encabezado</Text>
        <View style={[pStyles.previewHeader, { backgroundColor: colorPrimario + '15' }]}>
          {logo ? (
            <Image source={{ uri: `data:image/jpeg;base64,${logo}` }} style={pStyles.previewLogo} resizeMode="contain" />
          ) : (
            <View style={[pStyles.previewLogoPlaceholder, { backgroundColor: colorPrimario + '30' }]}>
              <Text style={[pStyles.previewLogoText, { color: colorPrimario }]}>B</Text>
            </View>
          )}
          <View>
            <Text style={pStyles.previewSaludo}>Buenos días 👋</Text>
            <Text style={[pStyles.previewNegocio, { color: colorPrimario }]}>Mi Bodega</Text>
          </View>
        </View>
      </Card>

      {/* Logo */}
      <Card style={{ gap: Spacing.md }}>
        <Text style={pStyles.secLabel}>Logo del negocio</Text>
        <Text style={pStyles.secSub}>Imagen cuadrada recomendada. Se comprimirá automáticamente.</Text>

        <View style={pStyles.logoRow}>
          {logo ? (
            <Image source={{ uri: `data:image/jpeg;base64,${logo}` }} style={pStyles.logoPreview} resizeMode="contain" />
          ) : (
            <View style={[pStyles.logoPreview, { backgroundColor: Colors.gray100, alignItems: 'center', justifyContent: 'center' }]}>
              <Ionicons name="image-outline" size={moderateScale(32)} color={Colors.gray400} />
            </View>
          )}
          <View style={{ flex: 1, gap: Spacing.sm }}>
            <TouchableOpacity style={pStyles.logoBtn} onPress={elegirLogo}>
              <Ionicons name="cloud-upload-outline" size={moderateScale(16)} color={Colors.primary} />
              <Text style={pStyles.logoBtnText}>{logo ? 'Cambiar imagen' : 'Subir logo'}</Text>
            </TouchableOpacity>
            {logo && (
              <TouchableOpacity style={[pStyles.logoBtn, { borderColor: Colors.danger }]} onPress={eliminarLogo}>
                <Ionicons name="trash-outline" size={moderateScale(16)} color={Colors.danger} />
                <Text style={[pStyles.logoBtnText, { color: Colors.danger }]}>Quitar logo</Text>
              </TouchableOpacity>
            )}
          </View>
        </View>

        <Button
          title="Guardar logo"
          onPress={guardarLogo}
          loading={logoLoading}
          fullWidth
          size="md"
        />
      </Card>

      {/* Color primario */}
      <Card style={{ gap: Spacing.md }}>
        <Text style={pStyles.secLabel}>Color principal</Text>
        <Text style={pStyles.secSub}>Se usa en botones, íconos y el fondo de las tarjetas principales.</Text>

        <View style={pStyles.paleta}>
          {PALETA_COLORES.map(c => (
            <TouchableOpacity
              key={c.hex}
              onPress={() => setColorPrimario(c.hex)}
              style={[
                pStyles.colorChip,
                { backgroundColor: c.hex },
                colorPrimario === c.hex && pStyles.colorChipSeleccionado,
              ]}
            >
              {colorPrimario === c.hex && (
                <Ionicons name="checkmark" size={moderateScale(16)} color={Colors.white} />
              )}
            </TouchableOpacity>
          ))}
        </View>

        <View style={pStyles.hexRow}>
          <View style={[pStyles.hexPreview, { backgroundColor: colorPrimario }]} />
          <Text style={pStyles.hexText}>{colorPrimario}</Text>
        </View>

        <Button
          title="Guardar color"
          onPress={guardarColores}
          loading={loading}
          fullWidth
          size="md"
        />
      </Card>
    </View>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// PANTALLA PRINCIPAL
// ─────────────────────────────────────────────────────────────────────────────
// [v2.2] Compras e inventario: solo 3 opciones, simples
function TabConfigCompras() {
  const [cfg, setCfg] = useState<{ alerta_perdida: boolean; productos_nuevos: 'BLOQUEADOS' | 'PREGUNTAR'; pedir_precio: boolean } | null>(null);
  const [guardando, setGuardando] = useState(false);
  useEffect(() => { comprasApi.configuracion().then((r) => setCfg(r.data)).catch(() => {}); }, []);
  const cambiar = async (c: NonNullable<typeof cfg>) => {
    const anterior = cfg;
    setCfg(c);
    setGuardando(true);
    try { await comprasApi.guardarConfiguracion(c); Toast.show({ type: 'success', text1: 'Guardado' }); }
    catch (e: any) { setCfg(anterior); Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'No se pudo guardar') }); }
    finally { setGuardando(false); }
  };
  if (!cfg) return <ActivityIndicator color={Colors.primary} style={{ marginTop: Spacing.lg }} />;
  const Opcion = ({ titulo, ayuda, valor, onCambiar }: { titulo: string; ayuda: string; valor: boolean; onCambiar: (v: boolean) => void }) => (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: Spacing.md }}>
      <View style={{ flex: 1 }}>
        <Text style={{ fontSize: Typography.base, fontWeight: '600', color: Colors.textPrimary }}>{titulo}</Text>
        <Text style={{ fontSize: Typography.sm, color: Colors.textSecondary }}>{ayuda}</Text>
      </View>
      <Switch value={valor} onValueChange={onCambiar} disabled={guardando} />
    </View>
  );
  return (
    <Card style={{ gap: Spacing.lg }}>
      <Text style={{ fontSize: Typography.sm, color: Colors.textSecondary }}>
        Cómo se sincronizan las compras a proveedores con tu inventario. Los costos se actualizan solos; el precio de venta siempre lo pones tú.
      </Text>
      <Opcion titulo="Alertarme si vendo a pérdida" ayuda="Avisa cuando el costo de compra iguala o supera tu precio de venta."
        valor={cfg.alerta_perdida} onCambiar={(v) => cambiar({ ...cfg, alerta_perdida: v })} />
      <Opcion titulo="Crear productos nuevos automáticamente" ayuda="Lo que no está en tu inventario se crea bloqueado hasta que le pongas precio. Si lo apagas, te pregunta uno por uno."
        valor={cfg.productos_nuevos === 'BLOQUEADOS'} onCambiar={(v) => cambiar({ ...cfg, productos_nuevos: v ? 'BLOQUEADOS' : 'PREGUNTAR' })} />
      <Opcion titulo="Pedir precio de venta al registrar la compra" ayuda="Si lo apagas, pones los precios después en Productos sin precio."
        valor={cfg.pedir_precio} onCambiar={(v) => cambiar({ ...cfg, pedir_precio: v })} />
    </Card>
  );
}

export default function AdminScreen() {
  const router = useRouter();
  const [usuarios, setUsuarios] = useState<any[]>([]);
  const [sesiones, setSesiones] = useState<any[]>([]);
  const [cupo, setCupo] = useState<{ max_dispositivos: number; en_uso: number; ultimo_intento_bloqueado: { fecha: string; detalle: string } | null } | null>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<'usuarios' | 'sesiones' | 'personalizacion' | 'qr' | 'compras'>('usuarios');
  const [modalPass, setModalPass] = useState<any>(null);
  const [modalCrear, setModalCrear] = useState(false);

  const cargar = async () => {
    try {
      const [uRes, sRes] = await Promise.all([adminApi.usuarios(), adminApi.sesiones()]);
      setUsuarios(uRes.data);
      setSesiones(sRes.data);
      // [v2.1] Cupo del plan. Si falla (backend anterior), el panel sigue igual.
      adminApi.resumenDispositivos().then((r) => setCupo(r.data)).catch(() => setCupo(null));
    } catch (e: any) {
      if (e.response?.status === 403) {
        Toast.show({ type: 'error', text1: 'Acceso denegado', text2: 'Solo administradores' });
        router.back();
      } else {
        Toast.show({ type: 'error', text1: 'Error al cargar panel admin', text2: mensajeErrorApi(e, '') });
      }
    } finally { setLoading(false); }
  };

  useEffect(() => { cargar(); }, []);

  const confirmarDesactivar = (usuario: any) => {
    Alert.alert(
      'Desactivar empleado',
      `¿Desactivar a "${usuario.nombre}"?\nNo podrá iniciar sesión y se cerrarán sus sesiones activas.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Desactivar', style: 'destructive',
          onPress: async () => {
            try {
              await adminApi.desactivarUsuario(usuario.id);
              Toast.show({ type: 'success', text1: `${usuario.nombre} desactivado` });
              cargar();
            } catch (e: any) {
              Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error') });
            }
          },
        },
      ]
    );
  };

  const confirmarCerrarSesion = (sesion: any) => {
    Alert.alert(
      'Expulsar dispositivo',
      `¿Expulsar el dispositivo de ${sesion.usuario_nombre}?\n${sesion.dispositivo || 'Dispositivo desconocido'}`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Expulsar', style: 'destructive',
          onPress: async () => {
            try {
              await adminApi.cerrarSesion(sesion.sesion_id);
              Toast.show({ type: 'success', text1: 'Sesión cerrada' });
              cargar();
            } catch {
              Toast.show({ type: 'error', text1: 'Error al cerrar sesión' });
            }
          },
        },
      ]
    );
  };

  if (loading) return <ActivityIndicator style={{ flex: 1 }} color={Colors.primary} size="large" />;

  const TABS = [
    { key: 'usuarios', icon: 'people', label: `Usuarios (${usuarios.length})` },
    { key: 'sesiones', icon: 'phone-portrait', label: `Dispositivos (${sesiones.length})` },
    { key: 'personalizacion', icon: 'color-palette', label: 'Diseño' },
    { key: 'qr', icon: 'qr-code', label: 'Cobro QR' },
    { key: 'compras', icon: 'cube', label: 'Compras' },
  ] as const;

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      {modalPass && <ModalCambiarPassword usuario={modalPass} onClose={() => setModalPass(null)} onSuccess={cargar} />}
      {modalCrear && <ModalCrearUsuario onClose={() => setModalCrear(false)} onSuccess={cargar} />}

      {/* Header */}
      <View style={styles.header}>
        <TouchableOpacity onPress={() => router.back()}>
          <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>Panel de administración</Text>
        <View style={{ width: moderateScale(22) }} />
      </View>

      {/* Tabs — [v2.3] desplazables y con aire entre ellas (antes 5 apretadas y cortadas) */}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.tabsScroll} contentContainerStyle={styles.tabs}>
        {TABS.map(t => (
          <TouchableOpacity
            key={t.key}
            style={[styles.tab, tab === t.key && styles.tabActivo]}
            onPress={() => setTab(t.key)}
          >
            <Ionicons name={t.icon as any} size={moderateScale(16)} color={tab === t.key ? Colors.primary : Colors.textSecondary} />
            <Text style={[styles.tabLabel, tab === t.key && styles.tabLabelActivo]} numberOfLines={1}>
              {t.label}
            </Text>
          </TouchableOpacity>
        ))}
      </ScrollView>

      <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={styles.scroll}>

        {/* TAB USUARIOS */}
        {tab === 'usuarios' && (
          <>
            <TouchableOpacity style={styles.crearBtn} onPress={() => setModalCrear(true)}>
              <Ionicons name="person-add" size={moderateScale(18)} color={Colors.white} />
              <Text style={styles.crearBtnText}>Agregar empleado</Text>
            </TouchableOpacity>

            {usuarios.map(u => (
              <Card key={u.id} style={styles.usuarioCard}>
                <View style={styles.usuarioRow}>
                  <View style={[styles.avatar, { backgroundColor: u.es_admin ? Colors.primaryLight : Colors.gray100 }]}>
                    <Text style={[styles.avatarText, { color: u.es_admin ? Colors.primary : Colors.gray700 }]}>
                      {u.nombre.charAt(0).toUpperCase()}
                    </Text>
                  </View>
                  <View style={styles.usuarioInfo}>
                    <View style={styles.usuarioNombreRow}>
                      <Text style={styles.usuarioNombre}>{u.nombre}</Text>
                      {u.es_yo && <Text style={styles.yoLabel}> (tú)</Text>}
                    </View>
                    <Text style={styles.usuarioEmail}>{u.email}</Text>
                    <View style={styles.badgeRow}>
                      <View style={[styles.badge, { backgroundColor: u.es_admin ? Colors.primaryLight : Colors.gray100 }]}>
                        <Text style={[styles.badgeText, { color: u.es_admin ? Colors.primary : Colors.gray700 }]}>
                          {u.es_admin ? '⭐ Admin' : 'Empleado'}
                        </Text>
                      </View>
                      <View style={[styles.badge, { backgroundColor: u.sesiones_activas.length > 0 ? Colors.secondaryLight : Colors.gray100 }]}>
                        <Text style={[styles.badgeText, { color: u.sesiones_activas.length > 0 ? Colors.secondary : Colors.gray500 }]}>
                          {u.sesiones_activas.length} {u.sesiones_activas.length === 1 ? 'sesión' : 'sesiones'}
                        </Text>
                      </View>
                    </View>
                  </View>
                </View>

                <View style={styles.acciones}>
                  <TouchableOpacity style={[styles.accionBtn, { backgroundColor: Colors.primaryLight }]} onPress={() => setModalPass(u)}>
                    <Ionicons name="lock-closed-outline" size={moderateScale(14)} color={Colors.primary} />
                    <Text style={[styles.accionText, { color: Colors.primary }]}>Cambiar contraseña</Text>
                  </TouchableOpacity>
                  {!u.es_yo && (
                    <TouchableOpacity style={[styles.accionBtn, { backgroundColor: Colors.dangerLight }]} onPress={() => confirmarDesactivar(u)}>
                      <Ionicons name="person-remove-outline" size={moderateScale(14)} color={Colors.danger} />
                      <Text style={[styles.accionText, { color: Colors.danger }]}>Desactivar</Text>
                    </TouchableOpacity>
                  )}
                </View>

                {u.sesiones_activas.length > 0 && (
                  <View style={styles.sesionesSection}>
                    <Text style={styles.sesionesTitle}>Sesiones activas:</Text>
                    {u.sesiones_activas.map((s: any) => (
                      <View key={s.id} style={styles.sesionRow}>
                        <Ionicons name="phone-portrait-outline" size={moderateScale(12)} color={Colors.textSecondary} />
                        <Text style={styles.sesionText} numberOfLines={1}>
                          {s.dispositivo ? s.dispositivo.split('/')[0]?.trim() : 'Desconocido'}
                        </Text>
                        <Text style={styles.sesionFecha}>
                          {format(new Date(s.last_used_at || s.created_at), "d MMM HH:mm", { locale: es })}
                        </Text>
                      </View>
                    ))}
                  </View>
                )}
              </Card>
            ))}
          </>
        )}

        {/* TAB DISPOSITIVOS */}
        {tab === 'sesiones' && (
          <>
            <Card style={styles.infoCard}>
              <Ionicons name="information-circle-outline" size={moderateScale(18)} color={Colors.primary} />
              <Text style={styles.infoText}>
                {cupo
                  ? `${cupo.en_uso} de ${cupo.max_dispositivos} ${cupo.max_dispositivos === 1 ? 'dispositivo' : 'dispositivos'} de tu plan en uso. Expulsa uno que ya no uses para liberar el cupo.`
                  : 'Dispositivos conectados ahora. Expulsa cualquiera para liberar el cupo.'}
              </Text>
            </Card>
            {cupo?.ultimo_intento_bloqueado && (
              <Card style={[styles.infoCard, { borderColor: Colors.danger }]}>
                <Ionicons name="alert-circle-outline" size={moderateScale(18)} color={Colors.danger} />
                <Text style={styles.infoText}>
                  {`Ingreso bloqueado por el límite del plan: ${cupo.ultimo_intento_bloqueado.detalle} · `}
                  {format(new Date(cupo.ultimo_intento_bloqueado.fecha), "d 'de' MMM · HH:mm", { locale: es })}
                </Text>
              </Card>
            )}
            {sesiones.length === 0 ? (
              <View style={styles.empty}><Text style={styles.emptyText}>No hay dispositivos conectados</Text></View>
            ) : (
              sesiones.map(s => (
                <Card key={s.sesion_id} style={styles.sesionCard}>
                  <View style={styles.sesionCardRow}>
                    <View style={styles.sesionIconBox}>
                      <Ionicons name="phone-portrait" size={moderateScale(22)} color={s.es_yo ? Colors.primary : Colors.gray500} />
                    </View>
                    <View style={styles.sesionCardInfo}>
                      <View style={styles.usuarioNombreRow}>
                        <Text style={styles.sesionCardNombre}>{s.usuario_nombre}</Text>
                        {s.es_yo && <Text style={styles.yoLabel}> (este dispositivo)</Text>}
                      </View>
                      <Text style={styles.sesionCardDispositivo} numberOfLines={1}>{s.dispositivo || 'Dispositivo desconocido'}</Text>
                      <Text style={styles.sesionCardFecha}>
                        {format(new Date(s.last_used_at || s.created_at), "d 'de' MMM · HH:mm", { locale: es })}
                      </Text>
                    </View>
                    {!s.es_yo && (
                      <TouchableOpacity style={styles.expulsarBtn} onPress={() => confirmarCerrarSesion(s)}>
                        <Ionicons name="close-circle" size={moderateScale(26)} color={Colors.danger} />
                      </TouchableOpacity>
                    )}
                  </View>
                </Card>
              ))
            )}
          </>
        )}

        {/* TAB PERSONALIZACIÓN */}
        {tab === 'personalizacion' && <TabPersonalizacion />}

        {/* TAB COBRO QR */}
        {tab === 'qr' && <TabCobroQR />}
        {tab === 'compras' && <TabConfigCompras />}

      </ScrollView>
    </SafeAreaView>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// ESTILOS
// ─────────────────────────────────────────────────────────────────────────────
const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  headerTitle: { fontSize: Typography.lg, fontWeight: '700' as any, color: Colors.textPrimary },
  tabsScroll: { flexGrow: 0, marginBottom: Spacing.md },
  tabs: { flexDirection: 'row', gap: Spacing.sm, paddingHorizontal: Spacing.base, paddingVertical: 2 },
  tab: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, paddingVertical: Spacing.sm, paddingHorizontal: Spacing.md,
         borderRadius: Radius.full, backgroundColor: Colors.gray100, borderWidth: 1, borderColor: Colors.border },
  tabActivo: { backgroundColor: Colors.white, borderColor: Colors.primary, ...Shadow.sm },
  tabLabel: { fontSize: Typography.sm, color: Colors.textSecondary, fontWeight: '500' as any },
  tabLabelActivo: { color: Colors.primary, fontWeight: '700' as any },
  scroll: { paddingHorizontal: Spacing.base, paddingBottom: Spacing['3xl'], gap: Spacing.sm },
  crearBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.sm, backgroundColor: Colors.primary, borderRadius: Radius.lg, paddingVertical: Spacing.md, marginBottom: Spacing.xs },
  crearBtnText: { fontSize: Typography.base, color: Colors.white, fontWeight: '700' as any },
  usuarioCard: { gap: Spacing.md },
  usuarioRow: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.md },
  avatar: { width: moderateScale(44), height: moderateScale(44), borderRadius: Radius.full, alignItems: 'center', justifyContent: 'center' },
  avatarText: { fontSize: Typography.xl, fontWeight: '700' as any },
  usuarioInfo: { flex: 1, gap: 2 },
  usuarioNombreRow: { flexDirection: 'row', alignItems: 'center' },
  usuarioNombre: { fontSize: Typography.base, fontWeight: '700' as any, color: Colors.textPrimary },
  yoLabel: { fontSize: Typography.sm, color: Colors.textSecondary },
  usuarioEmail: { fontSize: Typography.sm, color: Colors.textSecondary },
  badgeRow: { flexDirection: 'row', gap: Spacing.xs, marginTop: 2 },
  badge: { paddingHorizontal: Spacing.sm, paddingVertical: 2, borderRadius: Radius.full },
  badgeText: { fontSize: Typography.xs, fontWeight: '600' as any },
  acciones: { flexDirection: 'row', gap: Spacing.sm },
  accionBtn: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 4, paddingVertical: Spacing.sm, borderRadius: Radius.md },
  accionText: { fontSize: Typography.xs, fontWeight: '600' as any },
  sesionesSection: { borderTopWidth: 1, borderTopColor: Colors.border, paddingTop: Spacing.sm, gap: 4 },
  sesionesTitle: { fontSize: Typography.xs, fontWeight: '600' as any, color: Colors.textSecondary, marginBottom: 2 },
  sesionRow: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  sesionText: { flex: 1, fontSize: Typography.xs, color: Colors.textSecondary },
  sesionFecha: { fontSize: Typography.xs, color: Colors.gray400 },
  infoCard: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'flex-start' },
  infoText: { flex: 1, fontSize: Typography.sm, color: Colors.textSecondary },
  empty: { alignItems: 'center', paddingVertical: Spacing['3xl'] },
  emptyText: { fontSize: Typography.base, color: Colors.textSecondary },
  sesionCard: {},
  sesionCardRow: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.md },
  sesionIconBox: { width: moderateScale(40), height: moderateScale(40), borderRadius: Radius.lg, backgroundColor: Colors.gray100, alignItems: 'center', justifyContent: 'center' },
  sesionCardInfo: { flex: 1, gap: 2 },
  sesionCardNombre: { fontSize: Typography.base, fontWeight: '700' as any, color: Colors.textPrimary },
  sesionCardDispositivo: { fontSize: Typography.xs, color: Colors.textSecondary },
  sesionCardFecha: { fontSize: Typography.xs, color: Colors.gray400 },
  sesionCardIp: { fontSize: Typography.xs, color: Colors.gray400 },
  expulsarBtn: { padding: Spacing.xs },
  gray700: { color: Colors.gray700 },
  gray500: { color: Colors.gray500 },
});

const mStyles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: Spacing.base, borderBottomWidth: 1, borderBottomColor: Colors.border },
  title: { fontSize: Typography.lg, fontWeight: '700' as any, color: Colors.textPrimary },
  body: { padding: Spacing.base, gap: Spacing.xs },
  avatarRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.md, marginBottom: Spacing.base, backgroundColor: Colors.gray100, padding: Spacing.md, borderRadius: Radius.lg },
  avatar: { width: moderateScale(48), height: moderateScale(48), borderRadius: Radius.full, backgroundColor: Colors.primaryLight, alignItems: 'center', justifyContent: 'center' },
  avatarText: { fontSize: Typography.xl, fontWeight: '700' as any, color: Colors.primary },
  userName: { fontSize: Typography.base, fontWeight: '700' as any, color: Colors.textPrimary },
  userEmail: { fontSize: Typography.sm, color: Colors.textSecondary },
  userBadge: { fontSize: Typography.xs, color: Colors.primary, fontWeight: '600' as any },
  avisoCard: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'flex-start', backgroundColor: Colors.warningLight, borderRadius: Radius.md, padding: Spacing.md, marginVertical: Spacing.md },
  avisoText: { flex: 1, fontSize: Typography.sm, color: Colors.textPrimary },
  infoBox: { flexDirection: 'row', gap: Spacing.sm, alignItems: 'flex-start', backgroundColor: Colors.primaryLight, borderRadius: Radius.md, padding: Spacing.md, marginVertical: Spacing.md },
  infoText: { flex: 1, fontSize: Typography.sm, color: Colors.primary },
  label: { fontSize: Typography.sm, fontWeight: '600' as any, color: Colors.textSecondary, marginTop: Spacing.md, marginBottom: 4 },
  inputRow: { position: 'relative' },
  input: { backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.lg, paddingHorizontal: Spacing.md, paddingVertical: Spacing.md, fontSize: Typography.base, color: Colors.textPrimary },
  eyeBtn: { position: 'absolute', right: Spacing.md, top: 0, bottom: 0, justifyContent: 'center' },
  errorText: { fontSize: Typography.xs, color: Colors.danger, marginTop: 2 },
});

const qrStyles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, borderLeftWidth: 3, paddingLeft: Spacing.sm },
  activeBadge: { paddingHorizontal: Spacing.sm, paddingVertical: 2, borderRadius: Radius.full },
  activeBadgeText: { fontSize: Typography.xs, fontWeight: '700' as any },
  row: { flexDirection: 'row', gap: Spacing.md, alignItems: 'center' },
  preview: { width: moderateScale(100), height: moderateScale(100), borderRadius: Radius.lg, borderWidth: 1, borderColor: Colors.border },
  empty: { backgroundColor: Colors.gray100, alignItems: 'center', justifyContent: 'center', gap: 4 },
  emptyText: { fontSize: Typography.xs, color: Colors.gray400 },
});

const pStyles = StyleSheet.create({
  secLabel: { fontSize: Typography.base, fontWeight: '700' as any, color: Colors.textPrimary },
  secSub: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: 2 },
  previewCard: { gap: Spacing.sm },
  previewHeader: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, padding: Spacing.md, borderRadius: Radius.lg },
  previewLogo: { width: moderateScale(36), height: moderateScale(36), borderRadius: Radius.md },
  previewLogoPlaceholder: { width: moderateScale(36), height: moderateScale(36), borderRadius: Radius.md, alignItems: 'center', justifyContent: 'center' },
  previewLogoText: { fontSize: Typography.xl, fontWeight: '700' as any },
  previewSaludo: { fontSize: Typography.xs, color: Colors.textSecondary },
  previewNegocio: { fontSize: Typography.base, fontWeight: '700' as any },
  logoRow: { flexDirection: 'row', gap: Spacing.md, alignItems: 'center' },
  logoPreview: { width: moderateScale(80), height: moderateScale(80), borderRadius: Radius.lg, borderWidth: 1, borderColor: Colors.border },
  logoBtn: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, borderWidth: 1.5, borderColor: Colors.primary, borderRadius: Radius.lg, paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  logoBtnText: { fontSize: Typography.sm, color: Colors.primary, fontWeight: '600' as any },
  paleta: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm },
  colorChip: { width: moderateScale(40), height: moderateScale(40), borderRadius: Radius.lg, alignItems: 'center', justifyContent: 'center' },
  colorChipSeleccionado: { borderWidth: 3, borderColor: Colors.white, ...Shadow.md },
  hexRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  hexPreview: { width: moderateScale(24), height: moderateScale(24), borderRadius: Radius.sm },
  hexText: { fontSize: Typography.base, fontWeight: '600' as any, color: Colors.textPrimary },
});
