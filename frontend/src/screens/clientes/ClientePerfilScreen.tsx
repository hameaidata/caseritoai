import React, { useState, useEffect, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity, ActivityIndicator, Linking, Alert, Clipboard, TextInput,
} from 'react-native';
import { Modal } from '../../components/common/Modal';
import * as FileSystem from 'expo-file-system/legacy'; // [v2] SDK 54: la API clásica pasó a /legacy
import * as Sharing from 'expo-sharing';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import Toast from 'react-native-toast-message';

import { clientesApi } from '../../services/api';
import { refrescarCatalogo } from '../../services/catalogoCache';
import { errorLogger } from '../../services/errorLogger';
import { useAuthStore } from '../../store/authStore';
import { useRealtimeStore } from '../../store/realtimeStore';
import { Card } from '../../components/common/Card';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { mensajeErrorApi } from '../../utils/mensajeErrorApi';
import { Ayuda } from '../../components/common/Ayuda';

export default function ClientePerfilScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { usuario } = useAuthStore();
  const esAdmin = usuario?.es_admin ?? false;

  const [cliente, setCliente] = useState<any>(null);
  const [movimientos, setMovimientos] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  // Modal de edición (solo admin)
  const [editVisible, setEditVisible] = useState(false);
  const [editNombre, setEditNombre] = useState('');
  const [editCelular, setEditCelular] = useState('');
  const [editNotas, setEditNotas] = useState('');
  const [guardando, setGuardando] = useState(false);

  useEffect(() => { cargar(); }, [id]);
  // [v2.2] Precarga el inventario para que el fiado tenga sugerencias al instante
  useEffect(() => { refrescarCatalogo(); }, []);

  // Tiempo real: si desde otro dispositivo se registra un movimiento de
  // ESTE cliente (fiado/pago por voz u otro medio), el saldo y la lista de
  // movimientos se refrescan solos, sin pull-to-refresh.
  const ultimoEvento = useRealtimeStore((s) => s.ultimoEvento);
  useEffect(() => {
    if (!ultimoEvento) return;
    if ((ultimoEvento.tipo === 'movimiento_cliente_creado' || ultimoEvento.tipo === 'cliente_actualizado') && ultimoEvento.data?.cliente_id === id) {
      cargar();
    }
  }, [ultimoEvento, id]);

  // Refresca el perfil (saldo + movimientos) cada vez que esta pantalla
  // vuelve a tener foco - ej. al volver de registrar un fiado/pago. El
  // useEffect de tiempo real de arriba depende del WebSocket (infra de
  // AWS aun no desplegada), asi que esto es lo que de verdad evita tener
  // que recargar la app entera a mano para ver el movimiento recien
  // registrado.
  useFocusEffect(
    useCallback(() => {
      cargar();
    }, [id])
  );

  const cargar = async () => {
    try {
      const [cRes, mRes] = await Promise.all([
        clientesApi.obtener(id),
        clientesApi.movimientos(id),
      ]);
      setCliente(cRes.data);
      setMovimientos(mRes.data);
    } catch (e) {
      errorLogger.log(e, 'ClientePerfil/cargar');
      Toast.show({ type: 'error', text1: 'Error al cargar cliente' });
    } finally {
      setLoading(false);
    }
  };

  const abrirEditar = () => {
    setEditNombre(cliente.nombre);
    setEditCelular(cliente.celular);
    setEditNotas(cliente.notas || '');
    setEditVisible(true);
  };

  const guardarEdicion = async () => {
    if (!editNombre.trim()) {
      Toast.show({ type: 'error', text1: 'El nombre es obligatorio' });
      return;
    }
    Alert.alert(
      'Confirmar cambios',
      `¿Guardar los cambios para "${editNombre}"?`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Guardar',
          onPress: async () => {
            setGuardando(true);
            try {
              const res = await clientesApi.actualizar(id, {
                nombre: editNombre.trim(),
                celular: editCelular.trim(),
                notas: editNotas.trim() || null,
              });
              setCliente(res.data);
              setEditVisible(false);
              Toast.show({ type: 'success', text1: 'Cliente actualizado' });
            } catch (e: any) {
              Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al guardar') });
            } finally {
              setGuardando(false);
            }
          },
        },
      ]
    );
  };

  const confirmarEliminar = () => {
    Alert.alert(
      '⚠️ Eliminar cliente',
      `¿Seguro que deseas eliminar a "${cliente.nombre}"?\n\nEsta acción no se puede deshacer. Se perderá todo el historial de fiados y pagos.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Eliminar',
          style: 'destructive',
          onPress: async () => {
            try {
              await clientesApi.eliminar(id);
              Toast.show({ type: 'success', text1: 'Cliente eliminado' });
              router.back();
            } catch (e: any) {
              Toast.show({ type: 'error', text1: 'Error al eliminar cliente' });
            }
          },
        },
      ]
    );
  };

  const confirmarEliminarMovimiento = (mov: any) => {
    Alert.alert(
      'Eliminar registro',
      `¿Eliminar este ${mov.tipo === 'FIADO' ? 'fiado' : 'cobro'} de S/${parseFloat(mov.monto).toFixed(2)}?\n\nEl saldo del cliente se ajustará automáticamente.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Eliminar',
          style: 'destructive',
          onPress: async () => {
            try {
              await clientesApi.eliminarMovimiento(id, mov.id);
              Toast.show({ type: 'success', text1: 'Registro eliminado' });
              cargar();
            } catch (e: any) {
              Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al eliminar') });
            }
          },
        },
      ]
    );
  };

  const abrirWhatsApp = async () => {
    if (!cliente?.celular) return;
    const mensaje = `Hola ${cliente.nombre}, tienes una deuda pendiente de S/${parseFloat(cliente.saldo).toFixed(2)}. Por favor comunícate para coordinar el pago. Gracias.`;
    const celularLimpio = cliente.celular.replace(/\D/g, '');
    const prefijo = celularLimpio.startsWith('51') ? '' : '51';
    const url = `whatsapp://send?phone=${prefijo}${celularLimpio}&text=${encodeURIComponent(mensaje)}`;
    const puedeAbrir = await Linking.canOpenURL(url);
    if (puedeAbrir) {
      Linking.openURL(url);
    } else {
      Clipboard.setString(mensaje);
      Alert.alert('WhatsApp no encontrado', 'El mensaje fue copiado al portapapeles.', [{ text: 'OK' }]);
    }
  };

  const toggleFavorito = async () => {
    try {
      await clientesApi.actualizar(id, { es_favorito: !cliente.es_favorito });
      setCliente((prev: any) => ({ ...prev, es_favorito: !prev.es_favorito }));
    } catch { }
  };

  const descargarPdf = async () => {
    Toast.show({ type: 'info', text1: 'Generando reporte...' });
    try {
      const res = await clientesApi.reportePdf(id);
      const reader = new FileReader();
      reader.readAsDataURL(res.data);
      reader.onloadend = async () => {
        const base64 = (reader.result as string).split(',')[1];
        const path = `${FileSystem.cacheDirectory}reporte_${cliente.nombre.replace(/\s/g, '_')}.pdf`;
        await FileSystem.writeAsStringAsync(path, base64, { encoding: FileSystem.EncodingType.Base64 });
        const puedeCompartir = await Sharing.isAvailableAsync();
        if (puedeCompartir) await Sharing.shareAsync(path, { mimeType: 'application/pdf' });
        else Toast.show({ type: 'error', text1: 'Compartir no disponible' });
      };
    } catch (e) {
      errorLogger.log(e, 'ClientePerfil/descargarPdf');
      Toast.show({ type: 'error', text1: 'Error al generar reporte' });
    }
  };

  if (loading) return <ActivityIndicator style={{ flex: 1 }} color={Colors.primary} size="large" />;
  if (!cliente) return null;

  const saldo = parseFloat(cliente.saldo);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>

      {/* Modal Editar — solo admin */}
      {esAdmin && (
        <Modal visible={editVisible} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => setEditVisible(false)}>
          <SafeAreaView style={styles.modalSafe} edges={['top']}>
            <View style={styles.modalHeader}>
              <TouchableOpacity onPress={() => setEditVisible(false)}>
                <Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} />
              </TouchableOpacity>
              <Text style={styles.modalTitle}>Editar cliente</Text>
              <TouchableOpacity onPress={guardarEdicion} disabled={guardando}>
                <Text style={[styles.modalGuardar, guardando && { opacity: 0.4 }]}>
                  {guardando ? 'Guardando...' : 'Guardar'}
                </Text>
              </TouchableOpacity>
            </View>

            <ScrollView contentContainerStyle={styles.modalBody} keyboardShouldPersistTaps="handled">
              <Text style={styles.inputLabel}>Nombre *</Text>
              <TextInput
                style={styles.input}
                value={editNombre}
                onChangeText={setEditNombre}
                placeholder="Nombre del cliente"
                placeholderTextColor={Colors.gray400}
                autoCapitalize="words"
              />
              <Text style={styles.inputLabel}>Celular</Text>
              <TextInput
                style={styles.input}
                value={editCelular}
                onChangeText={setEditCelular}
                placeholder="987654321"
                placeholderTextColor={Colors.gray400}
                keyboardType="phone-pad"
              />
              <Text style={styles.inputLabel}>Notas</Text>
              <TextInput
                style={[styles.input, styles.inputMulti]}
                value={editNotas}
                onChangeText={setEditNotas}
                placeholder="Dirección, referencia..."
                placeholderTextColor={Colors.gray400}
                multiline
                numberOfLines={3}
              />

              <TouchableOpacity style={styles.eliminarBtn} onPress={() => { setEditVisible(false); setTimeout(confirmarEliminar, 300); }}>
                <Ionicons name="trash-outline" size={moderateScale(18)} color={Colors.danger} />
                <Text style={styles.eliminarText}>Eliminar cliente</Text>
              </TouchableOpacity>
            </ScrollView>
          </SafeAreaView>
        </Modal>
      )}

      <ScrollView showsVerticalScrollIndicator={false}>
        {/* Header */}
        <View style={styles.header}>
          <TouchableOpacity onPress={() => router.back()} style={styles.back}>
            <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
          </TouchableOpacity>
          <View style={styles.headerCenter}>
            <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.headerTitle, { flexShrink: 1 }]} numberOfLines={2}>Perfil cliente</Text><Ayuda id="clientePerfil" /></View>
            <Text style={styles.headerSub}>Fiados y cobros</Text>
          </View>
          <View style={styles.headerRight}>
            <TouchableOpacity onPress={toggleFavorito} style={styles.headerIcon}>
              <Ionicons name={cliente.es_favorito ? 'star' : 'star-outline'} size={moderateScale(20)} color={cliente.es_favorito ? Colors.warning : Colors.gray400} />
            </TouchableOpacity>
            {esAdmin && (
              <TouchableOpacity onPress={abrirEditar} style={styles.headerIcon}>
                <Ionicons name="create-outline" size={moderateScale(20)} color={Colors.primary} />
              </TouchableOpacity>
            )}
          </View>
        </View>

        {/* Info de rol para usuario normal */}
        {!esAdmin && (
          <View style={styles.roleBadge}>
            <Ionicons name="information-circle-outline" size={moderateScale(14)} color={Colors.primary} />
            <Text style={styles.roleBadgeText}>Puedes registrar fiados y cobros. Contacta al administrador para editar o eliminar.</Text>
          </View>
        )}

        {/* Info cliente */}
        <Card style={styles.card}>
          <View style={styles.avatarRow}>
            <View style={styles.avatar}>
              <Text style={styles.avatarText}>{cliente.nombre.charAt(0).toUpperCase()}</Text>
            </View>
            <View style={styles.clienteInfo}>
              <Text style={styles.clienteNombre}>{cliente.nombre}</Text>
              <Text style={styles.clienteCelular}>{cliente.celular}</Text>
              <Text style={styles.clienteCodigo}>{cliente.codigo}</Text>
            </View>
          </View>
          <View style={[styles.saldoBox, { backgroundColor: saldo > 0 ? Colors.dangerLight : Colors.secondaryLight }]}>
            <Text style={[styles.saldoLabel, { color: saldo > 0 ? Colors.danger : Colors.secondary }]}>
              {saldo > 0 ? 'Deuda pendiente (fiado)' : 'Sin deuda'}
            </Text>
            <Text style={[styles.saldoMonto, { color: saldo > 0 ? Colors.danger : Colors.secondary }]}>
              S/{Math.abs(saldo).toFixed(2)}
            </Text>
          </View>
        </Card>

        {/* Acciones rápidas */}
        <View style={styles.acciones}>
          <TouchableOpacity style={[styles.accionBtn, { backgroundColor: Colors.primary }]}
            onPress={() => router.push({ pathname: '/clientes/[id]/movimiento', params: { id, tipo: 'FIADO' } })}>
            <Ionicons name="add-circle-outline" size={moderateScale(22)} color={Colors.white} />
            <Text style={styles.accionText}>Fiado</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[styles.accionBtn, { backgroundColor: Colors.secondary }]}
            onPress={() => router.push({ pathname: '/clientes/[id]/cobro', params: { id } })}>
            <Ionicons name="cash-outline" size={moderateScale(22)} color={Colors.white} />
            <Text style={styles.accionText}>Cobro</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[styles.accionBtn, { backgroundColor: '#25D366' }]} onPress={abrirWhatsApp} disabled={saldo <= 0}>
            <Ionicons name="logo-whatsapp" size={moderateScale(22)} color={Colors.white} />
            <Text style={styles.accionText}>Recordar</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[styles.accionBtn, { backgroundColor: Colors.gray700 }]} onPress={descargarPdf}>
            <Ionicons name="document-text-outline" size={moderateScale(22)} color={Colors.white} />
            <Text style={styles.accionText}>PDF</Text>
          </TouchableOpacity>
        </View>

        {/* Historial */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>Historial de fiados y cobros</Text>
          {movimientos.length === 0 ? (
            <View style={styles.emptyHistory}><Text style={styles.emptyText}>Sin movimientos aún</Text></View>
          ) : (
            movimientos.map((mov) => (
              <View key={mov.id} style={styles.movItem}>
                <View style={[styles.movIcon, { backgroundColor: mov.tipo === 'FIADO' ? Colors.dangerLight : Colors.secondaryLight }]}>
                  <Ionicons name={mov.tipo === 'FIADO' ? 'arrow-up' : 'arrow-down'} size={moderateScale(16)}
                    color={mov.tipo === 'FIADO' ? Colors.danger : Colors.secondary} />
                </View>
                <View style={styles.movInfo}>
                  <Text style={styles.movDesc}>
                    {mov.descripcion || (mov.tipo === 'FIADO' ? 'Fiado' : 'Cobro')}
                    {mov.metodo_pago ? ` · ${({ EFECTIVO: 'Efectivo', YAPE: 'Yape', PLIN: 'Plin', IZIPAY: 'Izipay', TARJETA: 'Tarjeta' } as Record<string, string>)[mov.metodo_pago] || mov.metodo_pago}` : ''}
                  </Text>
                  <Text style={styles.movFecha}>{format(new Date(mov.created_at), "d 'de' MMM · HH:mm", { locale: es })}</Text>
                </View>
                <View style={styles.movMontos}>
                  <Text style={[styles.movMonto, { color: mov.tipo === 'FIADO' ? Colors.danger : Colors.secondary }]}>
                    {mov.tipo === 'FIADO' ? '+' : '-'}S/{parseFloat(mov.monto).toFixed(2)}
                  </Text>
                  <Text style={styles.movSaldo}>S/{parseFloat(mov.saldo_resultante).toFixed(2)}</Text>
                </View>
                {esAdmin && (
                  <TouchableOpacity
                    style={styles.movEliminarBtn}
                    onPress={() => confirmarEliminarMovimiento(mov)}
                  >
                    <Ionicons name="trash-outline" size={moderateScale(16)} color={Colors.gray400} />
                  </TouchableOpacity>
                )}
              </View>
            ))
          )}
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: Spacing.base, paddingVertical: Spacing.md },
  back: { padding: Spacing.xs },
  headerCenter: { flex: 1, alignItems: 'center' },
  headerTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  headerSub: { fontSize: Typography.xs, color: Colors.primary, fontWeight: Typography.medium },
  headerRight: { flexDirection: 'row', gap: Spacing.sm },
  headerIcon: { padding: Spacing.xs },
  roleBadge: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, marginHorizontal: Spacing.base, marginBottom: Spacing.sm, backgroundColor: Colors.primaryLight, borderRadius: Radius.md, paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  roleBadgeText: { flex: 1, fontSize: Typography.xs, color: Colors.primary },
  card: { margin: Spacing.base, marginBottom: 0 },
  avatarRow: { flexDirection: 'row', alignItems: 'center', marginBottom: Spacing.base },
  avatar: { width: moderateScale(56), height: moderateScale(56), borderRadius: Radius.full, backgroundColor: Colors.primaryLight, alignItems: 'center', justifyContent: 'center', marginRight: Spacing.md },
  avatarText: { fontSize: Typography['2xl'], fontWeight: Typography.bold, color: Colors.primary },
  clienteInfo: { flex: 1 },
  clienteNombre: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary },
  clienteCelular: { fontSize: Typography.sm, color: Colors.textSecondary },
  clienteCodigo: { fontSize: Typography.xs, color: Colors.gray400 },
  saldoBox: { borderRadius: Radius.lg, padding: Spacing.base, alignItems: 'center' },
  saldoLabel: { fontSize: Typography.sm, fontWeight: Typography.medium },
  saldoMonto: { fontSize: Typography['4xl'], fontWeight: Typography.extrabold },
  acciones: { flexDirection: 'row', gap: Spacing.sm, marginHorizontal: Spacing.base, marginVertical: Spacing.base },
  accionBtn: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingVertical: Spacing.md, borderRadius: Radius.lg, gap: Spacing.xs },
  accionText: { fontSize: Typography.xs, color: Colors.white, fontWeight: Typography.semibold },
  section: { marginHorizontal: Spacing.base, marginBottom: Spacing.xl },
  sectionTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary, marginBottom: Spacing.md },
  movItem: { flexDirection: 'row', alignItems: 'center', backgroundColor: Colors.white, borderRadius: Radius.lg, padding: Spacing.md, marginBottom: Spacing.sm, borderWidth: 1, borderColor: Colors.border, ...Shadow.sm, gap: Spacing.xs },
  movEliminarBtn: { padding: Spacing.xs, marginLeft: Spacing.xs },
  movIcon: { width: moderateScale(36), height: moderateScale(36), borderRadius: Radius.full, alignItems: 'center', justifyContent: 'center', marginRight: Spacing.md },
  movInfo: { flex: 1 },
  movDesc: { fontSize: Typography.sm, fontWeight: Typography.medium, color: Colors.textPrimary },
  movFecha: { fontSize: Typography.xs, color: Colors.textSecondary },
  movMontos: { alignItems: 'flex-end' },
  movMonto: { fontSize: Typography.base, fontWeight: Typography.bold },
  movSaldo: { fontSize: Typography.xs, color: Colors.textSecondary },
  emptyHistory: { alignItems: 'center', paddingVertical: Spacing.xl },
  emptyText: { fontSize: Typography.sm, color: Colors.textSecondary },
  // Modal
  modalSafe: { flex: 1, backgroundColor: Colors.background },
  modalHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: Spacing.base, borderBottomWidth: 1, borderBottomColor: Colors.border },
  modalTitle: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.textPrimary },
  modalGuardar: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.primary },
  modalBody: { padding: Spacing.base, gap: Spacing.xs },
  inputLabel: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textSecondary, marginTop: Spacing.md, marginBottom: Spacing.xs },
  input: { backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.lg, paddingHorizontal: Spacing.md, paddingVertical: Spacing.md, fontSize: Typography.base, color: Colors.textPrimary },
  inputMulti: { height: moderateScale(80), textAlignVertical: 'top' },
  eliminarBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.sm, marginTop: Spacing['2xl'], paddingVertical: Spacing.md, borderWidth: 1, borderColor: Colors.danger, borderRadius: Radius.lg },
  eliminarText: { fontSize: Typography.base, color: Colors.danger, fontWeight: Typography.semibold },
});
