/**
 * [v2.2] Ícono de ayuda (!) pequeño junto al título de cada pantalla o sección.
 * Al tocarlo explica en pocas líneas cómo se usa esa parte. Textos: src/ayuda/contenido.ts
 *
 * Mientras el usuario no lo haya abierto nunca en esa pantalla, se muestra como una
 * pastilla «Ayuda» que late suavemente, para que se note que está ahí. Después de
 * abrirla una vez queda solo el ícono.
 */
import React, { useEffect, useRef, useState } from 'react';
import {
  View, Text, Modal, TouchableOpacity, Pressable, StyleSheet, StyleProp, ViewStyle, ScrollView, Animated,
  useWindowDimensions,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import AsyncStorage from '@react-native-async-storage/async-storage';

import { AYUDA } from '../../ayuda/contenido';
import { Colors, Typography, Spacing, Radius } from '../../theme';

const CLAVE = 'ayuda_vistas_v1';
let vistas: Set<string> | null = null;
let cargando: Promise<Set<string>> | null = null;

function cargarVistas(): Promise<Set<string>> {
  if (vistas) return Promise.resolve(vistas);
  if (!cargando) {
    cargando = AsyncStorage.getItem(CLAVE)
      .then((t) => { vistas = new Set<string>(t ? JSON.parse(t) : []); return vistas; })
      .catch(() => { vistas = new Set<string>(); return vistas; });
  }
  return cargando;
}

function marcarVista(id: string) {
  cargarVistas().then((v) => {
    if (v.has(id)) return;
    v.add(id);
    AsyncStorage.setItem(CLAVE, JSON.stringify([...v])).catch(() => {});
  });
}

interface Props { id: string; size?: number; style?: StyleProp<ViewStyle> }

export const Ayuda: React.FC<Props> = ({ id, size = 18, style }) => {
  const [abierto, setAbierto] = useState(false);
  const [nueva, setNueva] = useState(false);
  const pulso = useRef(new Animated.Value(0)).current;
  const { height } = useWindowDimensions();
  const tema = AYUDA[id];

  useEffect(() => {
    let vivo = true;
    cargarVistas().then((v) => { if (vivo) setNueva(!v.has(id)); });
    return () => { vivo = false; };
  }, [id]);

  useEffect(() => {
    if (!nueva) return;
    const anim = Animated.loop(Animated.sequence([
      Animated.timing(pulso, { toValue: 1, duration: 900, useNativeDriver: true }),
      Animated.timing(pulso, { toValue: 0, duration: 900, useNativeDriver: true }),
    ]));
    anim.start();
    return () => anim.stop();
  }, [nueva]);

  if (!tema) return null;

  const abrir = () => {
    setAbierto(true);
    if (nueva) { setNueva(false); marcarVista(id); }
  };
  const escala = pulso.interpolate({ inputRange: [0, 1], outputRange: [1, 1.08] });

  return (
    <>
      <TouchableOpacity onPress={abrir} hitSlop={{ top: 10, bottom: 10, left: 8, right: 8 }}
        accessibilityRole="button" accessibilityLabel={`Ayuda: ${tema.titulo}`} style={[styles.boton, style]}>
        {nueva ? (
          <Animated.View style={[styles.pastilla, { transform: [{ scale: escala }] }]}>
            <Ionicons name="alert-circle" size={size - 2} color={Colors.primary} />
            <Text style={styles.pastillaTexto}>Ayuda</Text>
          </Animated.View>
        ) : (
          <Ionicons name="alert-circle-outline" size={size} color={Colors.primary} />
        )}
      </TouchableOpacity>
      <Modal visible={abierto} transparent animationType="fade" onRequestClose={() => setAbierto(false)}>
        <Pressable style={styles.fondo} onPress={() => setAbierto(false)}>
          <Pressable style={[styles.hoja, { maxHeight: height * 0.8 }]} onPress={() => {}}>
            <View style={styles.cabecera}>
              <Ionicons name="alert-circle" size={22} color={Colors.primary} />
              <Text style={styles.titulo}>{tema.titulo}</Text>
            </View>
            <ScrollView style={{ flexGrow: 0 }} showsVerticalScrollIndicator={false}>
              {tema.puntos.map((p, i) => (
                <View key={i} style={styles.punto}>
                  <View style={styles.vineta}><Text style={styles.vinetaTexto}>{i + 1}</Text></View>
                  <Text style={styles.texto}>{p}</Text>
                </View>
              ))}
            </ScrollView>
            <TouchableOpacity style={styles.ok} onPress={() => setAbierto(false)}>
              <Text style={styles.okTexto}>Entendido</Text>
            </TouchableOpacity>
          </Pressable>
        </Pressable>
      </Modal>
    </>
  );
};

const styles = StyleSheet.create({
  boton: { marginLeft: 6, justifyContent: 'center', flexShrink: 0 },
  pastilla: { flexDirection: 'row', alignItems: 'center', gap: 3, backgroundColor: Colors.primaryLight,
              borderRadius: 999, paddingLeft: 4, paddingRight: 8, paddingVertical: 2 },
  pastillaTexto: { fontSize: 12, fontWeight: '700', color: Colors.primary },
  fondo: { flex: 1, backgroundColor: 'rgba(0,0,0,0.4)', justifyContent: 'center', paddingHorizontal: Spacing.md },
  hoja: { backgroundColor: Colors.white, borderRadius: Radius.md, padding: Spacing.md, width: '100%', maxWidth: 480, alignSelf: 'center' },
  cabecera: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, marginBottom: Spacing.sm },
  titulo: { fontSize: Typography.lg, fontWeight: '700', color: Colors.textPrimary, flex: 1, flexWrap: 'wrap' },
  punto: { flexDirection: 'row', gap: Spacing.sm, marginBottom: Spacing.sm, alignItems: 'flex-start' },
  vineta: { width: 20, height: 20, borderRadius: 10, backgroundColor: Colors.primaryLight, alignItems: 'center', justifyContent: 'center', marginTop: 1 },
  vinetaTexto: { color: Colors.primary, fontSize: 12, fontWeight: '700' },
  texto: { flex: 1, flexShrink: 1, fontSize: Typography.sm, color: Colors.textPrimary, lineHeight: 20 },
  ok: { backgroundColor: Colors.primary, borderRadius: Radius.md, paddingVertical: Spacing.sm + 2, alignItems: 'center', marginTop: Spacing.sm },
  okTexto: { color: Colors.white, fontWeight: '700', fontSize: Typography.base },
});

/** Aviso único en Inicio: cuenta que existe la ayuda en cada pantalla. Se cierra y no vuelve. */
const CLAVE_AVISO = 'ayuda_aviso_v1';
export const AvisoAyuda: React.FC = () => {
  const [ver, setVer] = useState(false);
  useEffect(() => { AsyncStorage.getItem(CLAVE_AVISO).then((v) => setVer(!v)).catch(() => {}); }, []);
  if (!ver) return null;
  const cerrar = () => { setVer(false); AsyncStorage.setItem(CLAVE_AVISO, '1').catch(() => {}); };
  return (
    <View style={aviso.caja}>
      <Ionicons name="alert-circle" size={20} color={Colors.primary} />
      <Text style={aviso.texto}>
        ¿Dudas? En cada pantalla, junto al título, toca <Text style={{ fontWeight: '700' }}>Ayuda</Text> para ver cómo se usa.
      </Text>
      <TouchableOpacity onPress={cerrar} hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}>
        <Ionicons name="close" size={18} color={Colors.textSecondary} />
      </TouchableOpacity>
    </View>
  );
};

const aviso = StyleSheet.create({
  caja: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, backgroundColor: Colors.primaryLight,
          borderRadius: Radius.md, padding: Spacing.sm, marginBottom: Spacing.md },
  texto: { flex: 1, flexShrink: 1, fontSize: Typography.sm, color: Colors.textPrimary, lineHeight: 19 },
});
