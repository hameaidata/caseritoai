# Despliegue del frontend — CaseritoAI (Android / Expo)

La app es 100% nativa (React Native/Expo), sin versión web — se distribuye
únicamente por Google Play Store. No usa ningún dominio propio.

**Arquitectura elegida:**

- **EAS Update (OTA)** — cambios de solo JavaScript/estilos/textos se
  publican al instante, sin pasar por revisión de Play Store. Corre en
  **cada push a `main`** que toque `frontend/**`.
- **EAS Build + EAS Submit** — cuando cambia algo nativo (versión,
  permisos, plugins, dependencias), se genera un `.aab` nuevo y se sube
  automáticamente al track **Internal testing** de Google Play. Corre
  solo cuando cambian archivos nativos-sensibles (ver paths en el
  workflow) o al disparar manualmente.
- La promoción de **Internal testing → Producción** es siempre manual,
  desde la consola de Play — nunca automática.
- Dentro de la app, un banner (`BannerActualizacion`) invita a actualizar
  cuando Play Store tiene una versión más nueva que la instalada.

**Importante — proyecto en "bare workflow":** este proyecto ya tiene
`frontend/android/` generado y versionado (no usa generación continua de
Expo), así que `runtimeVersion` **no puede** usar `{"policy": "appVersion"}`
— EAS lo rechaza con `CommandError: ... bare workflow ... runtime version
policies are not supported`. Por eso en `app.json` está como string literal
(`"runtimeVersion": "1.0.0"`). Consecuencia: **cuando cambies algo nativo
y subas una versión nueva, tienes que subir a mano tanto `version` como
`runtimeVersion` en `app.json`** (mantenerlos iguales es lo más simple) —
si no, un OTA de la versión vieja podría intentar aplicarse sobre un build
nativo distinto, o viceversa.

---

## 0. Instalar las dependencias nuevas (hazlo localmente, no por CI)

Ya dejé configurado `app.json` y `eas.json`, pero los paquetes en sí hay
que instalarlos desde tu máquina — así `expo install` resuelve las
versiones exactas compatibles con tu SDK (51) y actualiza
`package-lock.json` correctamente.

```powershell
cd frontend
npx expo install expo-updates expo-in-app-updates
```

Verifica que compile:

```powershell
npx tsc --noEmit
```

---

## 1. Login de EAS y token para CI

Si no lo has hecho antes:

```powershell
npx eas login
```

Para que GitHub Actions pueda correr `eas build`/`eas update` sin tu
sesión interactiva, genera un token de acceso:

**expo.dev → tu cuenta (ícono arriba a la derecha) → Access tokens →
Create token.** Cópialo — no se vuelve a mostrar.

Esto va al secret `EXPO_TOKEN` en GitHub (paso 5).

---

## 2. Crear la app en Play Console (manual, obligatorio)

Google **no permite** que la primera versión de una app nueva se suba por
API — el primer release siempre se hace a mano desde la consola web.
Después de eso, EAS Submit automatiza todo.

1. Ve a [Play Console](https://play.google.com/console) → **Crear app**.
2. Nombre: `CaseritoAI`. Idioma predeterminado: español (Perú/Latinoamérica).
3. Tipo: App. Gratuita o de pago: según definas (probablemente gratuita
   con suscripción in-app).
4. Completa el cuestionario de política de contenido y declaraciones
   (públicas/privadas, anuncios, etc.) — Play Console no deja avanzar sin
   esto.
5. **Configuración de la app → Presencia en la tienda → Ficha principal
   de Play Store**: ícono, capturas de pantalla, descripción corta y
   completa. Obligatorio antes de poder publicar en cualquier track.

### Primer build y subida manual

```powershell
cd frontend
eas build --platform android --profile production --non-interactive
```

Cuando termine, descarga el `.aab` (el comando imprime un link, o
`eas build:list` para verlo después). Luego:

**Play Console → tu app → Testing → Internal testing → Create new
release → sube el `.aab` manualmente → Save → Review release → Start
rollout to Internal testing.**

Con este primer release manual hecho, ya puedes agregar testers
(**Internal testing → Testers → agrega tu correo y el de quien más
pruebe**) y desde ahí en adelante, todo lo sube el CI/CD.

---

## 3. Service account de Google Cloud (para que EAS Submit suba solo)

1. **Google Cloud Console** → selecciona (o crea) un proyecto → **IAM y
   administración → Cuentas de servicio → Crear cuenta de servicio**.
   Nombre sugerido: `caseritoai-eas-submit`.
2. No hace falta asignarle roles de IAM en Google Cloud — los permisos
   reales se asignan dentro de Play Console (paso siguiente).
3. En la cuenta de servicio creada → **Claves → Agregar clave → Crear
   clave nueva → JSON** → se descarga un archivo `.json`. Ese es el que
   necesitas.
4. **Play Console → Configuración → Acceso a la API** → vincula el
   proyecto de Google Cloud si no está vinculado → busca la cuenta de
   servicio `caseritoai-eas-submit` → **Administrar permisos** → dale
   acceso de **Admin (release manager)** o al menos permisos de
   "Gestionar releases de producción/testing" sobre la app CaseritoAI
   únicamente.

Guarda el contenido completo de ese JSON — va al secret de GitHub
`GOOGLE_SERVICE_ACCOUNT_KEY` (todo el archivo, como un solo bloque de
texto/JSON, no una ruta).

**No subas ese archivo al repo.** Ya está en `.gitignore`
(`frontend/google-service-account.json`).

---

## 4. Secrets en GitHub

**Settings → Secrets and variables → Actions → New repository secret**

| Secret | Valor |
|---|---|
| `EXPO_TOKEN` | del paso 1 |
| `GOOGLE_SERVICE_ACCOUNT_KEY` | el JSON completo del paso 3 (pega todo el contenido) |

Con esto:

- `deploy-frontend-ota.yml` corre en cada push a `main` que toque
  `frontend/**` → publica OTA a la rama `production` de EAS Update.
- `deploy-frontend-build.yml` corre solo cuando cambian
  `frontend/app.json`, `frontend/eas.json`, `frontend/package.json`,
  `frontend/package-lock.json` o `frontend/android/**` → genera `.aab` y
  lo sube a Internal testing automáticamente (`autoIncrement: true` en
  `eas.json` se encarga de subir el `versionCode` solo, para que nunca
  falle por número repetido).

Ambos, **solo desde `main`** — mismo criterio que el backend.

**Gate de calidad:** ambos workflows corren primero un job `quality-gate`
(`tsc --noEmit`) — si el código no compila de tipos, ni el `.aab` se sube a
Play Store ni el OTA sale a producción. Está como job separado con
`needs:`, así que lo ves como paso independiente en la pestaña Actions.

**Verifica el channel de EAS Update antes de confiar en el OTA:**

```powershell
cd frontend
npx eas channel:list
npx eas branch:list
```

El build de `production` que subiste manualmente en el paso 2 debe tener un
channel asociado que apunte a la rama `production` (si corriste
`eas update:configure` alguna vez, ya debería existir). Si `channel:list`
sale vacío, créalo con `npx eas channel:create production` y genera un
build nuevo — un build viejo no trae el channel embebido, así que no
recibiría OTAs futuros hasta que lo reemplaces.

---

## 5. Verificación

- OTA: haz un cambio de texto/estilo, push a `main`, revisa la pestaña
  Actions de GitHub → el job `ota-update` debe terminar en verde. Abre la
  app instalada (build de Internal testing) y ciérrala/reábrela — debería
  recibir el bundle nuevo.
- Build nativo: cambia algo en `frontend/app.json` (ej. sube
  `versionCode` no hace falta, `autoIncrement` ya lo hace), push a
  `main` → el job `build-and-submit` debe terminar en verde y aparecer un
  release nuevo en **Play Console → Internal testing**.
- Banner de actualización nativa: instala una versión vieja desde Internal
  testing, luego sube una nueva — al abrir la app con la versión vieja
  debería aparecer el banner "Nueva versión disponible" (puede tardar
  unos minutos en propagarse en Play Store; ver sección "Testing In-App
  Updates" en la [documentación de expo-in-app-updates](https://github.com/SohelIslamImran/expo-in-app-updates#testing-in-app-updates)).
- Banner de actualización OTA: con la app instalada desde Internal testing,
  haz un cambio de solo JS/texto, push a `main`, espera a que
  `deploy-frontend-ota.yml` termine en verde, y reabre la app (o pásala a
  segundo plano y de vuelta) — debe aparecer "Hay mejoras listas". Nada se
  aplica hasta tocar "Actualizar" (`checkAutomatically: "NEVER"` en
  `app.json` es lo que evita que se aplique solo).

---

## 6. Costos esperados

| Componente | Modelo | Costo |
|---|---|---|
| EAS Build | 30 builds/mes gratis, luego pago por build | $0 si no pasas de 30 builds/mes (el build nativo solo corre cuando cambias algo nativo, no en cada push) |
| EAS Update (OTA) | Gratis, sin límite de volumen (uso razonable) | $0 |
| Google Play Console | Pago único de $25 al crear la cuenta de desarrollador | Ya cubierto (tienes cuenta) |
| GitHub Actions | Igual que el backend, dentro de minutos gratis/mes | $0 |
