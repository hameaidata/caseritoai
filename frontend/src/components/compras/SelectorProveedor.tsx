/** [v2.2] Elegir un proveedor existente o escribir uno nuevo (se crea al guardar la compra). */
import React, { useEffect, useState } from 'react';
import {
  View, Text, TextInput, FlatList, TouchableOpacity, StyleSheet,
} from 'react-native';
import { Modal } from '../common/Modal';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { proveedoresApi } from '../../services/api';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';

export interface ProveedorElegido { id?: string; nombre: string; ruc?: string | null; dias_credito?: number; saldo?: number }

export const SelectorProveedor: React.FC<{
  visible: boolean; etiquetaId: string; onCerrar: () => void; onElegir: (p: ProveedorElegido) => void;
}> = ({ visible, etiquetaId, onCerrar, onElegir }) => {
  const [q, setQ] = useState('');
  const [lista, setLista] = useState<any[]>([]);
  const [nuevo, setNuevo] = useState(false);
  const [nombre, setNombre] = useState('');
  const [ruc, setRuc] = useState('');

  useEffect(() => {
    if (!visible) return;
    const t = setTimeout(async () => {
      try { setLista((await proveedoresApi.listar(q || undefined)).data); } catch { setLista([]); }
    }, 250);
    return () => clearTimeout(t);
  }, [q, visible]);
  useEffect(() => { if (visible) { setNuevo(false); setNombre(''); setRuc(''); } }, [visible]);

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet" onRequestClose={onCerrar}>
      <SafeAreaView style={styles.safe} edges={['top']}>
        <View style={styles.header}>
          <TouchableOpacity onPress={onCerrar}><Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} /></TouchableOpacity>
          <Text style={styles.titulo}>{nuevo ? 'Proveedor nuevo' : 'Elegir proveedor'}</Text>
          {nuevo ? (
            <TouchableOpacity disabled={!nombre.trim()} onPress={() => { onElegir({ nombre: nombre.trim(), ruc: ruc.trim() || null }); onCerrar(); }}>
              <Text style={[styles.listo, !nombre.trim() && { opacity: 0.4 }]}>Listo</Text>
            </TouchableOpacity>
          ) : <View style={{ width: moderateScale(40) }} />}
        </View>
        {nuevo ? (
          <View style={{ padding: Spacing.md }}>
            <Text style={styles.label}>Nombre o razón social</Text>
            <TextInput style={styles.campo} value={nombre} onChangeText={setNombre} placeholder="Distribuidora…" placeholderTextColor={Colors.gray400} autoFocus />
            <Text style={styles.label}>{etiquetaId} (opcional)</Text>
            <TextInput style={styles.campo} value={ruc} onChangeText={setRuc} placeholder={etiquetaId} placeholderTextColor={Colors.gray400} autoCapitalize="characters" />
            <Text style={styles.ayuda}>Se crea al guardar la compra. Con el {etiquetaId} la app lo reconoce en tus próximas boletas.</Text>
          </View>
        ) : (
          <>
            <View style={styles.buscador}>
              <Ionicons name="search" size={18} color={Colors.textSecondary} />
              <TextInput style={styles.input} value={q} onChangeText={setQ} placeholder="Buscar proveedor" placeholderTextColor={Colors.gray400} />
            </View>
            <TouchableOpacity style={styles.nuevo} onPress={() => { setNuevo(true); setNombre(q); }}>
              <Ionicons name="add-circle-outline" size={20} color={Colors.primary} />
              <Text style={styles.nuevoTexto}>Proveedor nuevo{q ? `: "${q}"` : ''}</Text>
            </TouchableOpacity>
            <FlatList
              data={lista}
              keyExtractor={(p) => p.id}
              keyboardShouldPersistTaps="handled"
              renderItem={({ item }) => (
                <TouchableOpacity style={styles.item} onPress={() => { onElegir(item); onCerrar(); }}>
                  <Text style={styles.nombre}>{item.nombre}</Text>
                  <Text style={styles.detalle}>{item.ruc ? `${etiquetaId} ${item.ruc}` : `Sin ${etiquetaId}`}{item.dias_credito ? ` · crédito ${item.dias_credito} días` : ''}</Text>
                </TouchableOpacity>
              )}
            />
          </>
        )}
      </SafeAreaView>
    </Modal>
  );
};

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', padding: Spacing.md },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary },
  listo: { fontSize: Typography.base, fontWeight: '700', color: Colors.primary },
  buscador: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, marginHorizontal: Spacing.md, paddingHorizontal: Spacing.md,
              borderRadius: Radius.md, borderWidth: 1, borderColor: Colors.gray200, backgroundColor: Colors.white },
  input: { flex: 1, paddingVertical: Spacing.sm, fontSize: Typography.base, color: Colors.textPrimary },
  nuevo: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, padding: Spacing.md },
  nuevoTexto: { color: Colors.primary, fontWeight: '600', fontSize: Typography.base },
  item: { paddingVertical: Spacing.sm, paddingHorizontal: Spacing.md, borderBottomWidth: 1, borderBottomColor: Colors.gray100 },
  nombre: { fontSize: Typography.base, color: Colors.textPrimary, fontWeight: '600' },
  detalle: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: 2 },
  label: { fontSize: Typography.sm, color: Colors.textSecondary, marginBottom: Spacing.xs, marginTop: Spacing.sm },
  campo: { borderWidth: 1, borderColor: Colors.gray200, borderRadius: Radius.md, padding: Spacing.sm, fontSize: Typography.base,
           color: Colors.textPrimary, backgroundColor: Colors.white },
  ayuda: { fontSize: Typography.sm, color: Colors.textSecondary, marginTop: Spacing.md },
});
