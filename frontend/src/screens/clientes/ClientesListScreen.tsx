import React, { useState, useEffect, useCallback, memo, useMemo } from 'react';
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  TextInput, RefreshControl, ActivityIndicator,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { useFocusEffect } from '@react-navigation/native';
import { Ionicons } from '@expo/vector-icons';
import Toast from 'react-native-toast-message';

import { clientesApi } from '../../services/api';
import { useRealtimeStore } from '../../store/realtimeStore';
import { SaldoBadge } from '../../components/common/SaldoBadge';
import { Colors, Typography, Spacing, Radius, moderateScale, Shadow } from '../../theme';
import { Ayuda } from '../../components/common/Ayuda';

interface Cliente {
  id: string;
  codigo: string;
  nombre: string;
  celular: string;
  saldo: number;
  es_favorito: boolean;
  whatsapp_validado: boolean;
}

// Definido fuera del componente para evitar recreación en cada render
const ClienteItem = memo(({ item, onPress }: { item: Cliente; onPress: (id: string) => void }) => (
  <TouchableOpacity style={styles.card} onPress={() => onPress(item.id)} activeOpacity={0.7}>
    <View style={styles.avatar}>
      <Text style={styles.avatarText}>{item.nombre.charAt(0).toUpperCase()}</Text>
    </View>
    <View style={styles.info}>
      <View style={styles.row}>
        <Text style={styles.nombre} numberOfLines={1}>{item.nombre}</Text>
        {item.es_favorito && <Ionicons name="star" size={moderateScale(14)} color={Colors.warning} />}
        {item.whatsapp_validado && <Ionicons name="logo-whatsapp" size={moderateScale(14)} color={Colors.secondary} />}
      </View>
      <Text style={styles.celular}>{item.celular}</Text>
      <Text style={styles.codigo}>{item.codigo}</Text>
    </View>
    <SaldoBadge monto={item.saldo} size="sm" />
  </TouchableOpacity>
));

export default function ClientesListScreen() {
  const router = useRouter();
  const [clientes, setClientes] = useState<Cliente[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [search, setSearch] = useState('');
  const [soloFavoritos, setSoloFavoritos] = useState(false);

  const cargar = useCallback(async (q?: string, favs?: boolean, signal?: AbortSignal) => {
    try {
      const res = await clientesApi.listar(q, favs);
      if (signal?.aborted) return;
      setClientes(res.data);
    } catch (e: any) {
      if (e?.name === 'AbortError' || e?.code === 'ERR_CANCELED') return;
      Toast.show({ type: 'error', text1: 'Error al cargar clientes' });
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    cargar(search, soloFavoritos, ctrl.signal);
    return () => ctrl.abort();
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => cargar(search, soloFavoritos, ctrl.signal), 400);
    return () => { clearTimeout(timer); ctrl.abort(); };
  }, [search, soloFavoritos]);

  const onRefresh = useCallback(() => {
    setRefreshing(true);
    cargar(search, soloFavoritos);
  }, [search, soloFavoritos]);

  // Tiempo real: cuando otro dispositivo crea un cliente o registra un
  // movimiento (fiado/pago), este dispositivo refresca la lista solo —
  // sin que el usuario tenga que hacer pull-to-refresh manualmente.
  // OJO: esto depende del WebSocket (backend WS_MANAGEMENT_ENDPOINT +
  // infra de AWS de README_DEPLOY.md seccion 14), que por ahora no esta
  // desplegado - por eso el refresco de mas abajo (useFocusEffect) es el
  // que de verdad soluciona "no veo lo que acabo de crear/editar" mientras
  // esa infra no este lista.
  const ultimoEvento = useRealtimeStore((s) => s.ultimoEvento);
  useEffect(() => {
    if (!ultimoEvento) return;
    if (ultimoEvento.tipo === 'cliente_creado' || ultimoEvento.tipo === 'cliente_actualizado' || ultimoEvento.tipo === 'movimiento_cliente_creado') {
      cargar(search, soloFavoritos);
    }
  }, [ultimoEvento]);

  // Refresca la lista cada vez que esta pantalla vuelve a tener foco (ej.
  // al volver de "Nuevo cliente" o del perfil de un cliente tras editarlo
  // o registrar un movimiento). Antes, sin esto, la pantalla de lista
  // solo cargaba datos una vez al montarse - como expo-router mantiene
  // esta pantalla montada bajo las tabs, volver a ella con router.back()
  // no la remonta, asi que lo recien creado/editado no aparecia hasta
  // recargar la app entera a mano.
  useFocusEffect(
    useCallback(() => {
      cargar(search, soloFavoritos);
    }, [search, soloFavoritos])
  );

  const irAPerfil = useCallback((id: string) => {
    router.push({ pathname: '/clientes/[id]', params: { id } });
  }, [router]);

  const renderCliente = useCallback(({ item }: { item: Cliente }) => (
    <ClienteItem item={item} onPress={irAPerfil} />
  ), [irAPerfil]);

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      {/* Header */}
      <View style={styles.header}>
        <View>
          <View style={{ flexDirection: 'row', alignItems: 'center', flexShrink: 1, minWidth: 0 }}><Text style={[styles.title, { flexShrink: 1 }]} numberOfLines={2}>Clientes</Text><Ayuda id="clientes" /></View>
          <Text style={styles.subtitle}>Fiados y cobros</Text>
        </View>
        <TouchableOpacity
          style={styles.addBtn}
          onPress={() => router.push('/clientes/nuevo')}
        >
          <Ionicons name="add" size={moderateScale(22)} color={Colors.white} />
        </TouchableOpacity>
      </View>

      {/* Buscador */}
      <View style={styles.searchRow}>
        <View style={styles.searchBox}>
          <Ionicons name="search" size={moderateScale(18)} color={Colors.gray400} />
          <TextInput
            style={styles.searchInput}
            placeholder="Buscar por nombre o celular..."
            placeholderTextColor={Colors.gray400}
            value={search}
            onChangeText={setSearch}
          />
          {search.length > 0 && (
            <TouchableOpacity onPress={() => setSearch('')}>
              <Ionicons name="close-circle" size={moderateScale(18)} color={Colors.gray400} />
            </TouchableOpacity>
          )}
        </View>
        <TouchableOpacity
          style={[styles.filtroBtn, soloFavoritos && styles.filtroBtnActive]}
          onPress={() => setSoloFavoritos(!soloFavoritos)}
        >
          <Ionicons name="star" size={moderateScale(18)} color={soloFavoritos ? Colors.white : Colors.warning} />
        </TouchableOpacity>
      </View>

      {loading ? (
        <ActivityIndicator style={styles.loader} color={Colors.primary} size="large" />
      ) : (
        <FlatList
          data={clientes}
          keyExtractor={(item) => item.id}
          renderItem={renderCliente}
          contentContainerStyle={styles.list}
          showsVerticalScrollIndicator={false}
          removeClippedSubviews={true}
          maxToRenderPerBatch={10}
          updateCellsBatchingPeriod={50}
          initialNumToRender={12}
          windowSize={5}
          getItemLayout={(_, index) => ({ length: 76, offset: 76 * index, index })}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} colors={[Colors.primary]} tintColor={Colors.primary} />}
          ListEmptyComponent={
            <View style={styles.empty}>
              <Text style={styles.emptyEmoji}>👥</Text>
              <Text style={styles.emptyTitle}>Sin clientes aún</Text>
              <Text style={styles.emptyHint}>Toca el botón + para agregar tu primer cliente</Text>
            </View>
          }
        />
      )}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: Colors.background },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: Spacing.base,
    paddingVertical: Spacing.md,
  },
  title: { fontSize: Typography['2xl'], fontWeight: Typography.bold, color: Colors.textPrimary },
  subtitle: { fontSize: Typography.xs, color: Colors.primary, fontWeight: Typography.medium },
  addBtn: {
    width: moderateScale(40),
    height: moderateScale(40),
    borderRadius: Radius.full,
    backgroundColor: Colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  searchRow: { flexDirection: 'row', gap: Spacing.sm, paddingHorizontal: Spacing.base, marginBottom: Spacing.md },
  searchBox: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.sm,
    backgroundColor: Colors.white,
    borderRadius: Radius.lg,
    paddingHorizontal: Spacing.md,
    borderWidth: 1,
    borderColor: Colors.border,
    height: moderateScale(46),
  },
  searchInput: { flex: 1, fontSize: Typography.base, color: Colors.textPrimary },
  filtroBtn: {
    width: moderateScale(46),
    height: moderateScale(46),
    borderRadius: Radius.lg,
    backgroundColor: Colors.white,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: Colors.border,
  },
  filtroBtnActive: { backgroundColor: Colors.warning, borderColor: Colors.warning },
  list: { paddingHorizontal: Spacing.base, paddingBottom: Spacing.xl },
  card: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: Colors.white,
    borderRadius: Radius.lg,
    padding: Spacing.md,
    marginBottom: Spacing.sm,
    borderWidth: 1,
    borderColor: Colors.border,
    ...Shadow.sm,
  },
  avatar: {
    width: moderateScale(44),
    height: moderateScale(44),
    borderRadius: Radius.full,
    backgroundColor: Colors.primaryLight,
    alignItems: 'center',
    justifyContent: 'center',
    marginRight: Spacing.md,
  },
  avatarText: { fontSize: Typography.lg, fontWeight: Typography.bold, color: Colors.primary },
  info: { flex: 1, marginRight: Spacing.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs },
  nombre: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.textPrimary, flex: 1 },
  celular: { fontSize: Typography.sm, color: Colors.textSecondary },
  codigo: { fontSize: Typography.xs, color: Colors.gray400 },
  loader: { flex: 1 },
  empty: { alignItems: 'center', paddingTop: Spacing['4xl'] },
  emptyEmoji: { fontSize: moderateScale(48), marginBottom: Spacing.base },
  emptyTitle: { fontSize: Typography.lg, fontWeight: Typography.semibold, color: Colors.textPrimary },
  emptyHint: { fontSize: Typography.sm, color: Colors.textSecondary, textAlign: 'center', marginTop: Spacing.sm },
});
