import React, { useState, useEffect, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  ActivityIndicator, Alert, TextInput, Modal,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';
import Toast from 'react-native-toast-message';

import { proveedoresApi } from '../../../src/services/api';
import { useAuthStore } from '../../../src/store/authStore';
import { useRealtimeStore } from '../../../src/store/realtimeStore';
import { Card } from '../../../src/components/common/Card';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../../src/theme';
import { mensajeErrorApi } from '../../../src/utils/mensajeErrorApi';

export default function ProveedorPerfilScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { usuario } = useAuthStore();
  const esAdmin = usuario?.es_admin ?? false;

  const [proveedor, setProveedor] = useState<any>(null);
  const [movimientos, setMovimientos] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  // Modal de edición (solo admin)
  const [editVisible, setEditVisible] = useState(false);
  const [editNombre, setEditNombre] = useState('');
  const [editCelular, setEditCelular] = useState('');
  const [editRuc, setEditRuc] = useState('');
  const [editNotas, setEditNotas] = useState('');
  const [guardando, setGuardando] = useState(false);

  // Modal de edición de un movimiento ya guardado — disponible para
  // CUALQUIER usuario del negocio (a diferencia de eliminar, que es solo
  // admin). Solo permite corregir descripción/comprobante, nunca el monto
  // ni el tipo, para no afectar el saldo ya calculado.
  const [editMovVisible, setEditMovVisible] = useState(false);
  const [editMovTarget, setEditMovTarget] = useState<any>(null);
  const [editMovDescripcion, setEditMovDescripcion] = useState('');
  const [editMovComprobante, setEditMovComprobante] = useState('');
  const [guardandoMov, setGuardandoMov] = useState(false);

  useEffect(() => { cargar(); }, [id]);

  // Tiempo real: si desde otro celular registran una compra/pago de este
  // mismo proveedor, el saldo y el historial se refrescan solos.
  const ultimoEvento = useRealtimeStore((s) => s.ultimoEvento);
  useEffect(() => {
    if (!ultimoEvento) return;
    if (ultimoEvento.tipo === 'movimiento_proveedor_creado' && ultimoEvento.data?.proveedor_id === id) {
      cargar();
    }
  }, [ultimoEvento]);

  // Refresca el perfil (saldo + movimientos) cada vez que esta pantalla
  // vuelve a tener foco - ej. al volver de registrar una compra/pago. El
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
      const [pRes, mRes] = await Promise.all([
        proveedoresApi.obtener(id),
        proveedoresApi.movimientos(id),
      ]);
      setProveedor(pRes.data);
      setMovimientos(mRes.data);
    } catch {
      Toast.show({ type: 'error', text1: 'Error al cargar proveedor' });
    } finally {
      setLoading(false);
    }
  };

  const abrirEditar = () => {
    setEditNombre(proveedor.nombre);
    setEditCelular(proveedor.celular || '');
    setEditRuc(proveedor.ruc || '');
    setEditNotas(proveedor.notas || '');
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
              const res = await proveedoresApi.actualizar(id, {
                nombre: editNombre.trim(),
                celular: editCelular.trim() || null,
                ruc: editRuc.trim() || null,
                notas: editNotas.trim() || null,
              });
              setProveedor(res.data);
              setEditVisible(false);
              Toast.show({ type: 'success', text1: 'Proveedor actualizado' });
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
      '⚠️ Eliminar proveedor',
      `¿Seguro que deseas eliminar a "${proveedor.nombre}"?\n\nEsta acción no se puede deshacer. Se perderá todo el historial de compras y pagos.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Eliminar',
          style: 'destructive',
          onPress: async () => {
            try {
              await proveedoresApi.eliminar(id);
              Toast.show({ type: 'success', text1: 'Proveedor eliminado' });
              router.back();
            } catch {
              Toast.show({ type: 'error', text1: 'Error al eliminar proveedor' });
            }
          },
        },
      ]
    );
  };

  const abrirEditarMovimiento = (mov: any) => {
    setEditMovTarget(mov);
    setEditMovDescripcion(mov.descripcion || '');
    setEditMovComprobante(mov.numero_comprobante || '');
    setEditMovVisible(true);
  };

  const guardarEdicionMovimiento = async () => {
    setGuardandoMov(true);
    try {
      await proveedoresApi.actualizarMovimiento(id, editMovTarget.id, {
        descripcion: editMovDescripcion.trim() || undefined,
        numero_comprobante: editMovComprobante.trim() || undefined,
      });
      setEditMovVisible(false);
      Toast.show({ type: 'success', text1: 'Registro actualizado' });
      cargar();
    } catch (e: any) {
      Toast.show({ type: 'error', text1: mensajeErrorApi(e, 'Error al guardar') });
    } finally {
      setGuardandoMov(false);
    }
  };

  const confirmarEliminarMovimiento = (mov: any) => {
    Alert.alert(
      'Eliminar registro',
      `¿Eliminar esta ${mov.tipo === 'COMPRA' ? 'compra' : 'pago'} de S/${parseFloat(mov.monto).toFixed(2)}?\n\nEl saldo del proveedor se ajustará automáticamente.`,
      [
        { text: 'Cancelar', style: 'cancel' },
        {
          text: 'Eliminar',
          style: 'destructive',
          onPress: async () => {
            try {
              await proveedoresApi.eliminarMovimiento(id, mov.id);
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

  if (loading) return <ActivityIndicator style={{ flex: 1 }} color={Colors.warning} size="large" />;
  if (!proveedor) return null;

  const saldo = parseFloat(proveedor.saldo);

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
              <Text style={styles.modalTitle}>Editar proveedor</Text>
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
                placeholder="Nombre del proveedor"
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
              <Text style={styles.inputLabel}>RUC</Text>
              <TextInput
                style={styles.input}
                value={editRuc}
                onChangeText={setEditRuc}
                placeholder="20123456789"
                placeholderTextColor={Colors.gray400}
                keyboardType="numeric"
              />
              <Text style={styles.inputLabel}>Notas</Text>
              <TextInput
                style={[styles.input, styles.inputMulti]}
                value={editNotas}
                onChangeText={setEditNotas}
                placeholder="Dirección, referencias..."
                placeholderTextColor={Colors.gray400}
                multiline
                numberOfLines={3}
              />

              <TouchableOpacity
                style={styles.eliminarBtn}
                onPress={() => { setEditVisible(false); setTimeout(confirmarEliminar, 300); }}>
                <Ionicons name="trash-outline" size={moderateScale(18)} color={Colors.danger} />
                <Text style={styles.eliminarText}>Eliminar proveedor</Text>
              </TouchableOpacity>
            </ScrollView>
          </SafeAreaView>
        </Modal>
      )}

      {/* Modal Editar movimiento — disponible para TODOS los usuarios del
          negocio (no solo admin). Solo descripción/comprobante; el monto y
          el tipo quedan fijos para no romper el historial financiero. */}
      <Modal visible={editMovVisible} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => setEditMovVisible(false)}>
        <SafeAreaView style={styles.modalSafe} edges={['top']}>
          <View style={styles.modalHeader}>
            <TouchableOpacity onPress={() => setEditMovVisible(false)}>
              <Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} />
            </TouchableOpacity>
            <Text style={styles.modalTitle}>Editar registro</Text>
            <TouchableOpacity onPress={guardarEdicionMovimiento} disabled={guardandoMov}>
              <Text style={[styles.modalGuardar, guardandoMov && { opacity: 0.4 }]}>
                {guardandoMov ? 'Guardando...' : 'Guardar'}
              </Text>
            </TouchableOpacity>
          </View>

          <ScrollView contentContainerStyle={styles.modalBody} keyboardShouldPersistTaps="handled">
            <Text style={styles.inputLabel}>Descripción</Text>
            <TextInput
              style={styles.input}
              value={editMovDescripcion}
              onChangeText={setEditMovDescripcion}
              placeholder="Descripción del movimiento"
              placeholderTextColor={Colors.gray400}
            />
            <Text style={styles.inputLabel}>N° de comprobante</Text>
            <TextInput
              style={styles.input}
              value={editMovComprobante}
              onChangeText={setEditMovComprobante}
              placeholder="F001-000123"
              placeholderTextColor={Colors.gray400}
              autoCapitalize="characters"
            />
          </ScrollView>
        </SafeAreaView>
      </Modal>

      <ScrollView showsVerticalScrollIndicator={false}>
        {/* Header */}
        <View style={styles.header}>
          <TouchableOpacity onPress={() => router.back()} style={styles.back}>
            <Ionicons name="arrow-back" size={moderateScale(22)} color={Colors.textPrimary} />
          </TouchableOpacity>
          <View style={styles.headerCenter}>
            <Text style={styles.headerTitle}>Proveedor</Text>
            <Text style={styles.headerSub}>Compras y pagos</Text>
          </View>
          {esAdmin ? (
            <TouchableOpacity onPress={abrirEditar} style={styles.back}>
              <Ionicons name="create-outline" size={moderateScale(20)} color={Colors.warning} />
            </TouchableOpacity>
          ) : (
            <View style={{ width: moderateScale(32) }} />
          )}
        </View>

        {/* Info de rol para usuario normal */}
        {!esAdmin && (
          <View style={styles.roleBadge}>
            <Ionicons name="information-circle-outline" size={moderateScale(14)} color={Colors.warning} />
            <Text style={styles.roleBadgeText}>Puedes registrar compras y pagos, y corregir la descripción de un registro. Solo el administrador puede eliminar.</Text>
          </View>
        )}

        <Card style={styles.card}>
          <View style={styles.avatarRow}>
            <View style={[styles.avatar, { backgroundColor: Colors.warningLight }]}>
              <Text style={[styles.avatarText, { color: Colors.warning }]}>{proveedor.nombre.charAt(0).toUpperCase()}</Text>
            </View>
            <View style={styles.info}>
              <Text style={styles.nombre}>{proveedor.nombre}</Text>
              {proveedor.celular ? <Text style={styles.sub}>{proveedor.celular}</Text> : null}
              {proveedor.ruc ? <Text style={styles.sub}>RUC: {proveedor.ruc}</Text> : null}
              <Text style={styles.codigo}>{proveedor.codigo}</Text>
            </View>
          </View>
          <View style={[styles.saldoBox, { backgroundColor: saldo > 0 ? Colors.warningLight : Colors.secondaryLight }]}>
            <Text style={[styles.saldoLabel, { color: saldo > 0 ? Colors.warning : Colors.secondary }]}>
              {saldo > 0 ? 'Debes pagar (compras)' : 'Sin deuda pendiente'}
            </Text>
            <Text style={[styles.saldoMonto, { color: saldo > 0 ? Colors.warning : Colors.secondary }]}>
              S/{Math.abs(saldo).toFixed(2)}
            </Text>
          </View>
        </Card>

        {/* Acciones */}
        <View style={styles.acciones}>
          <TouchableOpacity
            style={[styles.accionBtn, { backgroundColor: Colors.warning }]}
            onPress={() => router.push({ pathname: '/proveedores/[id]/movimiento', params: { id, tipo: 'COMPRA', entidad: 'proveedor' } })}>
            <Ionicons name="add-circle-outline" size={moderateScale(22)} color={Colors.white} />
            <Text style={styles.accionText}>Compra</Text>
          </TouchableOpacity>
          <TouchableOpacity
            style={[styles.accionBtn, { backgroundColor: Colors.secondary }]}
            onPress={() => router.push({ pathname: '/proveedores/[id]/movimiento', params: { id, tipo: 'PAGO', entidad: 'proveedor', saldoActual: String(saldo) } })}>
            <Ionicons name="cash-outline" size={moderateScale(22)} color={Colors.white} />
            <Text style={styles.accionText}>Pago</Text>
          </TouchableOpacity>
          {esAdmin && (
            <TouchableOpacity
              style={[styles.accionBtn, { backgroundColor: Colors.dangerLight, borderWidth: 1, borderColor: Colors.danger }]}
              onPress={confirmarEliminar}>
              <Ionicons name="trash-outline" size={moderateScale(22)} color={Colors.danger} />
              <Text style={[styles.accionText, { color: Colors.danger }]}>Eliminar</Text>
            </TouchableOpacity>
          )}
        </View>

        {/* Historial */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>Historial de compras y pagos</Text>
          {movimientos.length === 0 ? (
            <View style={styles.emptyHistory}><Text style={styles.emptyText}>Sin movimientos aún</Text></View>
          ) : (
            movimientos.map((mov) => (
              <View key={mov.id} style={styles.movItem}>
                <View style={[styles.movIcon, { backgroundColor: mov.tipo === 'COMPRA' ? Colors.warningLight : Colors.secondaryLight }]}>
                  <Ionicons name={mov.tipo === 'COMPRA' ? 'arrow-up' : 'arrow-down'} size={moderateScale(16)}
                    color={mov.tipo === 'COMPRA' ? Colors.warning : Colors.secondary} />
                </View>
                <View style={styles.movInfo}>
                  <Text style={styles.movDesc}>{mov.descripcion || (mov.tipo === 'COMPRA' ? 'Compra' : 'Pago')}</Text>
                  <Text style={styles.movFecha}>{format(new Date(mov.created_at), "d MMM · HH:mm", { locale: es })}</Text>
                </View>
                <View style={styles.movMontos}>
                  <Text style={[styles.movMonto, { color: mov.tipo === 'COMPRA' ? Colors.warning : Colors.secondary }]}>
                    {mov.tipo === 'COMPRA' ? '+' : '-'}S/{parseFloat(mov.monto).toFixed(2)}
                  </Text>
                  <Text style={styles.movSaldo}>S/{parseFloat(mov.saldo_resultante).toFixed(2)}</Text>
                </View>
                <TouchableOpacity
                  style={styles.movEliminarBtn}
                  onPress={() => abrirEditarMovimiento(mov)}
                >
                  <Ionicons name="pencil-outline" size={moderateScale(16)} color={Colors.gray400} />
                </TouchableOpacity>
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
  headerSub: { fontSize: Typography.xs, color: Colors.warning, fontWeight: Typography.medium },
  roleBadge: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, marginHorizontal: Spacing.base, marginBottom: Spacing.sm, backgroundColor: Colors.warningLight, borderRadius: Radius.md, paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm },
  roleBadgeText: { flex: 1, fontSize: Typography.xs, color: Colors.warning },
  card: { margin: Spacing.base, marginBottom: 0 },
  avatarRow: { flexDirection: 'row', alignItems: 'center', marginBottom: Spacing.base },
  avatar: { width: moderateScale(56), height: moderateScale(56), borderRadius: Radius.full, alignItems: 'center', justifyContent: 'center', marginRight: Spacing.md },
  avatarText: { fontSize: Typography['2xl'], fontWeight: Typography.bold },
  info: { flex: 1 },
  nombre: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary },
  sub: { fontSize: Typography.sm, color: Colors.textSecondary },
  codigo: { fontSize: Typography.xs, color: Colors.gray400 },
  saldoBox: { borderRadius: Radius.lg, padding: Spacing.base, alignItems: 'center' },
  saldoLabel: { fontSize: Typography.sm, fontWeight: Typography.medium },
  saldoMonto: { fontSize: Typography['4xl'], fontWeight: Typography.extrabold },
  acciones: { flexDirection: 'row', gap: Spacing.sm, margin: Spacing.base },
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
  modalGuardar: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.warning },
  modalBody: { padding: Spacing.base, gap: Spacing.xs },
  inputLabel: { fontSize: Typography.sm, fontWeight: Typography.semibold, color: Colors.textSecondary, marginTop: Spacing.md, marginBottom: Spacing.xs },
  input: { backgroundColor: Colors.white, borderWidth: 1, borderColor: Colors.border, borderRadius: Radius.lg, paddingHorizontal: Spacing.md, paddingVertical: Spacing.md, fontSize: Typography.base, color: Colors.textPrimary },
  inputMulti: { height: moderateScale(80), textAlignVertical: 'top' },
  eliminarBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.sm, marginTop: Spacing['2xl'], paddingVertical: Spacing.md, borderWidth: 1, borderColor: Colors.danger, borderRadius: Radius.lg },
  eliminarText: { fontSize: Typography.base, color: Colors.danger, fontWeight: Typography.semibold },
});
