import React, { useState, useEffect, useCallback, memo } from 'react';
import {
  View, Text, StyleSheet, FlatList, TouchableOpacity, TextInput, ActivityIndicator,
} from 'react-native';
import { Modal } from './Modal';
import * as Contacts from 'expo-contacts';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';
import { Colors, Typography, Spacing, Radius, moderateScale } from '../../theme';
import { solicitarPermisoContactos } from '../../services/permisos';

interface Contacto {
  nombre: string;
  celular: string;
}

interface Props {
  visible: boolean;
  onClose: () => void;
  onSelect: (contacto: Contacto) => void;
}

export function ContactPickerModal({ visible, onClose, onSelect }: Props) {
  const [contactos, setContactos] = useState<Contacto[]>([]);
  const [filtrados, setFiltrados] = useState<Contacto[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (visible) cargarContactos();
  }, [visible]);

  useEffect(() => {
    if (!search.trim()) {
      setFiltrados(contactos.slice(0, 50));
      return;
    }
    const q = search.toLowerCase();
    setFiltrados(
      contactos.filter(c =>
        c.nombre.toLowerCase().includes(q) || c.celular.includes(q)
      ).slice(0, 50)
    );
  }, [search, contactos]);

  const cargarContactos = async () => {
    setLoading(true);
    try {
      const concedido = await solicitarPermisoContactos();
      if (!concedido) {
        onClose();
        return;
      }
      const { data } = await Contacts.getContactsAsync({
        fields: [Contacts.Fields.PhoneNumbers, Contacts.Fields.Name],
        sort: Contacts.SortTypes.FirstName,
      });
      const lista: Contacto[] = [];
      for (const c of data) {
        if (!c.name || !c.phoneNumbers?.length) continue;
        for (const tel of c.phoneNumbers) {
          // [v2.1] Igual que el backend: sin +51/0051 para que "+51 987 654 321"
          // y "987654321" sean el mismo cliente; descarta números imposibles.
          let num = (tel.number || '').replace(/\D/g, '');
          if (num.startsWith('0051')) num = num.slice(4);
          if (num.length === 11 && num.startsWith('519')) num = num.slice(2);
          if (num.length >= 9 && num.length <= 15) {
            lista.push({ nombre: c.name, celular: num });
            break;
          }
        }
      }
      setContactos(lista);
      setFiltrados(lista.slice(0, 50));
    } catch (e) {
      Toast.show({ type: 'error', text1: 'Error al cargar contactos' });
      onClose();
    } finally {
      setLoading(false);
    }
  };

  const handleSelect = (c: Contacto) => {
    onSelect(c);
    setSearch('');
    onClose();
  };

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <View style={styles.container}>
        <View style={styles.header}>
          <Text style={styles.title}>Seleccionar contacto</Text>
          <TouchableOpacity onPress={onClose}>
            <Ionicons name="close" size={moderateScale(24)} color={Colors.textPrimary} />
          </TouchableOpacity>
        </View>

        <View style={styles.searchBox}>
          <Ionicons name="search" size={moderateScale(18)} color={Colors.gray400} />
          <TextInput
            style={styles.searchInput}
            placeholder="Buscar por nombre o número..."
            placeholderTextColor={Colors.gray400}
            value={search}
            onChangeText={setSearch}
            autoFocus
          />
          {search.length > 0 && (
            <TouchableOpacity onPress={() => setSearch('')}>
              <Ionicons name="close-circle" size={moderateScale(18)} color={Colors.gray400} />
            </TouchableOpacity>
          )}
        </View>

        {loading ? (
          <View style={styles.center}>
            <ActivityIndicator color={Colors.primary} size="large" />
            <Text style={styles.loadingText}>Cargando contactos...</Text>
          </View>
        ) : (
          <FlatList
            data={filtrados}
            keyExtractor={(_, i) => i.toString()}
            renderItem={({ item }) => (
              <TouchableOpacity style={styles.item} onPress={() => handleSelect(item)} activeOpacity={0.7}>
                <View style={styles.avatar}>
                  <Text style={styles.avatarText}>{item.nombre.charAt(0).toUpperCase()}</Text>
                </View>
                <View>
                  <Text style={styles.nombre}>{item.nombre}</Text>
                  <Text style={styles.celular}>{item.celular}</Text>
                </View>
              </TouchableOpacity>
            )}
            ListEmptyComponent={
              <View style={styles.center}>
                <Text style={styles.emptyText}>No se encontraron contactos</Text>
              </View>
            }
            keyboardShouldPersistTaps="handled"
          />
        )}
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  header: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    padding: Spacing.base, borderBottomWidth: 1, borderBottomColor: Colors.border,
  },
  title: { fontSize: Typography.xl, fontWeight: Typography.bold, color: Colors.textPrimary },
  searchBox: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.sm,
    margin: Spacing.base, backgroundColor: Colors.white,
    borderRadius: Radius.lg, paddingHorizontal: Spacing.md,
    borderWidth: 1, borderColor: Colors.border, height: moderateScale(46),
  },
  searchInput: { flex: 1, fontSize: Typography.base, color: Colors.textPrimary },
  item: {
    flexDirection: 'row', alignItems: 'center', gap: Spacing.md,
    paddingHorizontal: Spacing.base, paddingVertical: Spacing.md,
    borderBottomWidth: 1, borderBottomColor: Colors.border,
  },
  avatar: {
    width: moderateScale(40), height: moderateScale(40), borderRadius: Radius.full,
    backgroundColor: Colors.primaryLight, alignItems: 'center', justifyContent: 'center',
  },
  avatarText: { fontSize: Typography.base, fontWeight: Typography.bold, color: Colors.primary },
  nombre: { fontSize: Typography.base, fontWeight: Typography.medium, color: Colors.textPrimary },
  celular: { fontSize: Typography.sm, color: Colors.textSecondary },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: Spacing['4xl'] },
  loadingText: { marginTop: Spacing.base, color: Colors.textSecondary },
  emptyText: { color: Colors.textSecondary, fontSize: Typography.base },
});
