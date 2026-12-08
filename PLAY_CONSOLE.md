# Google Play Console: guía para que CaseritoAI no vuelva a quedar observada

> [v2.1] Acompaña a la app **2.1.0** (Expo SDK 54, target API 36).
> [APRENDE] Play revisa **tres cosas** distintas: (1) el **binario** (`.aab`: target API, permisos, 16 KB), (2) las **declaraciones** que llenas en la consola (seguridad de datos, acceso a la app, permisos) y (3) que lo declarado **coincida** con lo que hace la app. La mayoría de las observaciones vienen de (3): un permiso en el manifest que no está justificado, o un dato que se envía al servidor y no está declarado.

---

## 0. Orden recomendado

1. Push de la rama, y el workflow compila y sube el `.aab` a **Internal testing** (§1).
2. Instalarlo en tu teléfono y probar el checklist de §7.
3. Llenar o actualizar las declaraciones de §2 a §5 (se hace **una vez**, y se revisa solo si cambian permisos o datos).
4. Recién entonces, promover a prueba cerrada o producción.

---

## 1. Internal testing (para actualizar desde tu celular)

1. **Play Console → CaseritoAI → Pruebas → Pruebas internas → Testers**: crea una lista de correo y agrega tu cuenta de Google (la del teléfono).
2. Copia el **enlace de participación** ("Join on the web"), ábrelo en el teléfono y acepta.
3. Cada `.aab` que suba el workflow a la pista `internal` te aparece como actualización en Play Store, en minutos y sin revisión completa.
4. **Verificar el target API del binario subido:** *Versión → Explorador de app bundles → (versión) → Detalles*. Debe decir **SDK de destino 36** y no mostrar la advertencia de "páginas de 16 KB".

Lanzar el build a mano (PowerShell, en tu PC):

```powershell
git push origin <tu-rama>
gh workflow run deploy-frontend-build.yml --ref <tu-rama>
gh run watch    # sigue la corrida
```

---

## 2. Política de privacidad y eliminación de cuenta

| Campo en Play Console | Dónde | Valor |
|---|---|---|
| Política de privacidad | *Contenido de la app → Política de privacidad* | `https://caseritoai.hameraidata.com/privacidad` |
| URL para eliminar la cuenta | *Contenido de la app → Seguridad de los datos → Eliminación de datos* | `https://caseritoai.hameraidata.com/eliminar-cuenta` |
| ¿Se puede eliminar desde la app? | mismo formulario | **Sí**: *Acerca de → Tu cuenta → Eliminar mi cuenta* |
| ¿Se pueden borrar datos sin borrar la cuenta? | mismo formulario | No (respuesta honesta: la eliminación es de la cuenta completa) |

Comprobar antes de enviar, desde CloudShell o cualquier terminal:

```bash
curl -sI https://caseritoai.hameraidata.com/privacidad     | grep -iE "HTTP/|cache-control|x-cache"
curl -sI https://caseritoai.hameraidata.com/eliminar-cuenta | grep -iE "HTTP/|cache-control|x-cache"
# Esperado: HTTP/2 200 y cache-control: public, max-age=3600
```

---

## 3. Seguridad de los datos (Data safety)

[APRENDE] "Recopilado" significa que el dato **sale del teléfono** hacia un servidor. Los proveedores que procesan datos **en tu nombre** (AWS, Neon, Upstash, OpenAI, Culqi) **no** cuentan como "compartido". Por eso se responde "recopilado: sí" y "compartido: no".

Respuestas generales:
- ¿Recopila o comparte datos? **Sí**
- ¿Cifrados en tránsito? **Sí** (todo es HTTPS o WSS vía CloudFront y API Gateway)
- ¿El usuario puede pedir que se borren? **Sí** (URL de §2)

| Categoría en Play | Tipo | ¿Recopilado? | ¿Obligatorio? | Finalidad | Origen en la app |
|---|---|---|---|---|---|
| Información personal | Nombre, correo | Sí | Obligatorio | Funcionalidad, administración de la cuenta | Registro y usuarios del negocio |
| Información personal | Teléfono | Sí | Opcional | Funcionalidad | Datos del negocio y de clientes |
| Información financiera | Historial de compras / otra info financiera | Sí | Obligatorio | Funcionalidad | Ventas, compras, fiados y pagos de suscripción (la tarjeta la procesa **Culqi**; la app no guarda números de tarjeta) |
| Contactos | Contactos | Sí | Opcional | Funcionalidad | Solo los contactos que el usuario **elige importar** como clientes |
| Audio | Grabaciones de voz | Sí | Opcional | Funcionalidad | Se envían a transcripción (OpenAI Whisper) y **no se almacenan** → marca "procesado de forma efímera" |
| Fotos | Fotos | Sí | Opcional | Funcionalidad | Logo del negocio y QR de Yape/Plin |
| Info y rendimiento de la app | — | **No** | — | — | No hay Crashlytics, Sentry ni analytics |
| Identificadores del dispositivo | Dispositivo u otros IDs | **Sí** | Obligatorio | Funcionalidad de la app, seguridad y cumplimiento (administración de la cuenta) | Huella (hash) del Android ID + modelo del teléfono, para hacer cumplir el **límite de dispositivos del plan** (v2.1). **No** es el ID de publicidad: declara también "La app no usa ID de publicidad". Cifrado en tránsito; se borra con la cuenta. No se comparte |

> Si mañana agregas analytics, notificaciones push remotas con token de Expo, o cualquier SDK de terceros, **actualiza esta tabla antes de publicar**. Esa es la causa número 1 de las observaciones.

---

## 4. Permisos que quedan en el `.aab` y cómo se justifican

Lista final (comprobar con `grep uses-permission frontend/android/app/src/main/AndroidManifest.xml`; las líneas con `tools:node="remove"` **no** llegan al binario):

| Permiso | Uso | ¿Requiere declaración? |
|---|---|---|
| `INTERNET`, `ACCESS_NETWORK_STATE`, `VIBRATE`, `RECEIVE_BOOT_COMPLETED`, `MODIFY_AUDIO_SETTINGS` | Normales | No |
| `POST_NOTIFICATIONS` | Recordatorios locales | No (se pide en tiempo de ejecución) |
| `RECORD_AUDIO` | **Función central**: registrar ventas por voz | No hay formulario, pero debe estar en Seguridad de datos (Audio) |
| `READ_CONTACTS` | Importar un cliente desde la agenda | Hoy no hay formulario obligatorio para apps con target 36. Si Play lo pide (la política de contactos aplica a target 37+), usa este texto: *"CaseritoAI permite al bodeguero registrar a un cliente de fiado eligiendo su nombre y teléfono de la agenda. Solo se lee el contacto que el usuario selecciona y solo cuando toca 'Importar de contactos'."* |

**Ya NO están** (no los vuelvas a agregar sin pasar por esta guía): `READ_MEDIA_IMAGES`, `READ_EXTERNAL_STORAGE`, `WRITE_EXTERNAL_STORAGE`, `CAMERA`, `WRITE_CONTACTS`, `SYSTEM_ALERT_WINDOW` ni ubicación.

[APRENDE] Las librerías de Expo agregan permisos al manifest por su cuenta. Si instalas una nueva, corre `npx expo prebuild -p android --clean` y revisa el diff del `AndroidManifest.xml` **antes** de hacer push. Para bloquear uno, agrégalo a `android.blockedPermissions` en `app.json`.

---

## 5. Otras declaraciones de "Contenido de la app"

| Declaración | Respuesta |
|---|---|
| **Acceso a la app** | "Todas o algunas funciones están restringidas" → da **una cuenta de prueba** (correo y contraseña de un negocio de demo con suscripción activa). Sin esto, el revisor ve solo el login y **rechaza**. No uses una cuenta real. |
| Anuncios | No contiene anuncios |
| Público objetivo | 18+ (herramienta de negocio) |
| Clasificación de contenido | Cuestionario IARC: categoría "Utilidad / Productividad", todo "No" |
| Apps de servicios financieros | "Mi app no ofrece ninguno de estos servicios" (registra ventas y fiados; no presta dinero ni procesa pagos de terceros) |
| Apps gubernamentales / salud / noticias | No |

---

## 6. Requisitos de la cuenta de desarrollador (no del código)

- **Verificación de identidad del desarrollador**: si Play Console muestra un aviso en *Inicio*, complétalo. Sin verificación se bloquean las publicaciones.
- **Cuenta personal creada después de nov-2023**: para pasar a **Producción** necesitas una **prueba cerrada con al menos 12 testers durante 14 días seguidos**. Internal testing no cuenta para este requisito.
- Mantén el correo de contacto y el sitio web del desarrollador al día en *Detalles de la ficha*.

---

## 7. Checklist en el teléfono (build de Internal testing)

- [ ] Login, venta por voz (pide micrófono una vez) y venta manual.
- [ ] Cambiar el logo desde Admin: se abre el **selector de fotos del sistema** sin pedir permiso.
- [ ] Importar un cliente desde contactos: pide permiso de contactos una sola vez.
- [ ] Exportar un reporte (Excel/PDF) y compartirlo.
- [ ] Notificación local de recordatorio.
- [ ] Mandar la app a segundo plano 5 minutos y volver: no se congela (módulo `RecreateActivity`).
- [ ] La barra de estado y la barra de gestos no tapan botones (edge-to-edge).
- [ ] *Acerca de → Política de privacidad* abre la página web.
- [ ] **Con una cuenta de prueba desechable:** *Eliminar mi cuenta* → vuelve al login → al entrar muestra la fecha de eliminación → *Recuperar mi cuenta* (web) la reactiva.

---

## 8. Calendario de políticas a vigilar

| Fecha | Requisito | Estado |
|---|---|---|
| 31-ago-2026 | Target API 36 para actualizaciones | ✅ v2.1.0 |
| 1-feb-2027 | Librerías nativas alineadas a 16 KB | ✅ NDK r27 / RN 0.81 (verificar en el Explorador de app bundles) |
| ~ago-2027 | Target API 37 (estimado, Google lo anuncia cada año) | Migrar a SDK 55 o 56 a inicios de 2027. Ahí entra la Nueva Arquitectura y `expo-av` → `expo-audio` |
