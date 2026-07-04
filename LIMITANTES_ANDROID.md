# Limitantes de CaseritoAI — Solo Android

## 1. Mercado excluido

**Usuarios iOS (iPhone) no pueden usar la app.**
En Perú, iPhone tiene ~20-25% de penetración en segmento urbano y en crecimiento.
Un comerciante que cambie de Android a iPhone pierde acceso a su herramienta.
→ **Riesgo de churn por cambio de dispositivo.**

---

## 2. Reconocimiento de voz

**Sin acceso a micrófono en segundo plano.**
Android restringe el acceso al micrófono cuando la app no está en primer plano.
El botón de voz solo funciona con la app activa y visible.
No puedes tener escucha pasiva ni shortcuts de voz del sistema como alternativa real sin permisos especiales.

**Fragmentación de Android.**
El reconocimiento de voz nativo varía entre marcas (Samsung, Xiaomi, Huawei, Motorola).
Algunos fabricantes matan procesos en background agresivamente (Xiaomi MIUI, Realme UI).
→ Hay que probar en múltiples marcas, no solo en Pixel/emulador.

---

## 3. Notificaciones para recordatorios

**Android 13+ requiere permiso explícito** para notificaciones.
Muchos usuarios lo deniegan por defecto.
Los recordatorios de deuda dependen de que el usuario conceda este permiso.
Sin notificaciones → el sistema de recordatorios pierde efectividad.

**Fabricantes con battery optimization agresiva** (Xiaomi, Oppo, Vivo) matan workers en background.
WorkManager ayuda pero no garantiza ejecución en todos los dispositivos.

---

## 4. Importar contactos

**Android 10+ requiere permiso READ_CONTACTS.**
Google Play puede pedir justificación del uso de este permiso en el proceso de revisión.
Si el permiso es rechazado por política de Play Store, la funcionalidad "Importar desde contactos" desaparece.
→ El registro manual sería el único camino.

---

## 5. Apertura de WhatsApp

**Depende de que WhatsApp esté instalado.**
El flujo de recordatorio (abrir WhatsApp con mensaje prellenado) usa un Intent.
Si el comerciante no tiene WhatsApp → funcionalidad rota.
No hay fallback nativo (SMS API requiere permiso SEND_SMS que Play Store restringe fuertemente para apps de terceros).

---

## 6. Distribución y actualizaciones

**Solo Google Play como canal oficial.**
- Revisión de Play Store puede demorar 1-7 días para la primera publicación.
- Cada actualización requiere revisión (1-3 días).
- Publicar fuera de Play Store (APK directo) es posible pero:
  - Android muestra advertencias de seguridad al usuario.
  - No hay actualización automática.
  - Soporte técnico se vuelve complicado.

**Google Play Developer Account:** $25 USD pago único (no es limitante grave pero hay que considerarlo).

---

## 7. Almacenamiento local y offline

**Sin modo offline real por defecto.**
Si el comerciante pierde internet (frecuente en zonas rurales/mercados), no puede registrar fiados.
React Native necesita implementación explícita de sync offline (SQLite local + cola de sync).
Sin esto, la app es inutilizable sin conexión.
→ **Limitante crítica para el mercado objetivo (bodegas en zonas con conectividad intermitente).**

---

## 8. PDF y Excel

**React Native no genera PDFs nativamente.**
Requiere librería externa (react-native-pdf, expo-print) o generar el PDF en el backend y descargarlo.
En Android, el directorio de descargas requiere permiso WRITE_EXTERNAL_STORAGE en Android < 10.
En Android 10+ se usa MediaStore API, que es más compleja de implementar.

---

## 9. Rendimiento en gama baja

El mercado objetivo (comerciantes de bodega) usa frecuentemente dispositivos de **gama baja-media**:
- 2-3GB RAM
- Procesadores Mediatek entry-level
- Android 10-12

React Native tiene overhead de JavaScript bridge.
Pantallas con listas largas (historial de movimientos) pueden ser lentas si no se optimizan con FlatList y `getItemLayout`.

---

## 10. Seguridad de datos

**Sin Secure Enclave en Android (a diferencia de iOS).**
El almacenamiento de tokens JWT en Android Keystore es seguro pero más complejo de implementar correctamente.
Si el token se guarda en AsyncStorage sin cifrar → vulnerabilidad en dispositivos rooteados.

---

## Resumen de criticidad

| Limitante | Criticidad | Solución |
|-----------|-----------|---------|
| Excluye usuarios iOS | Alta | Fase 2: publicar en iOS |
| Sin modo offline | **Crítica** | Implementar SQLite + sync queue desde V1 |
| Fragmentación Android (voz/notificaciones) | Alta | Probar en Xiaomi, Samsung, Motorola |
| Dependencia de WhatsApp instalado | Media | Advertir al usuario, fallback a copiar mensaje |
| Permiso contactos revocado | Media | Registro manual como alternativa |
| Play Store review (tiempo) | Baja | Planificar lanzamiento con 1 semana de margen |
| Gama baja (rendimiento) | Media | Optimizar FlatList, evitar re-renders |
| PDF descarga | Baja | Generar en backend, descargar con fetch |
