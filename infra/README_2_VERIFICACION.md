# README 2 — Verificar que todos los servicios de CaseritoAI están levantados

> Úsalo después de cada despliegue, cuando algo "no funciona" o como revisión semanal.
> Va de lo automático (2 minutos) a lo manual (detallado). Si el nivel 1 sale verde, normalmente basta.

## [APRENDE] Las capas que se verifican

```
Celular ─▶ DNS (Hostinger) ─▶ CloudFront ─▶ Lambda caseritoai-api ─▶ Neon · Upstash · OpenAI · Culqi · Correo
   └────▶ API Gateway WebSocket ─▶ Lambda caseritoai-ws ─▶ DynamoDB · Upstash
GitHub Actions: deploy · cron diario · build de Android
```

Cuando algo falla, se busca **de afuera hacia adentro**: primero el dominio, después la Lambda y al final cada servicio.

---

## Nivel 1 — Automático (2 minutos)

```powershell
$env:AWS_PROFILE = "caseritoai"
.\backend\.venv\Scripts\Activate.ps1
python infra\scripts\caseritoai_infra.py inventario   # ¿existe todo lo que debe existir?
python infra\scripts\caseritoai_infra.py verificar    # ¿cada servicio responde y con qué latencia?
```

**Resultado esperado:**

| Línea | Esperado | Si no… |
|---|---|---|
| `Lambda caseritoai-api` / `caseritoai-ws` | `Active · ...` | Ver nivel 2.2 |
| `Neon PostgreSQL` | OK, versión de PostgreSQL | Ver nivel 2.3 |
| `Neon · migraciones` | "al día" | Se aplica en el próximo deploy (o corre el workflow a mano) |
| `Clave efectiva CULQI_*` | origen BD o entorno | **Los pagos no funcionan** hasta configurarla |
| `Upstash Redis` | OK, pocos ms | La app sigue funcionando (cae a Postgres), pero más lenta |
| `OpenAI · whisper-1/gpt-4o/gpt-4o-mini` | OK | La voz no funciona |
| `Culqi` | OK, modo LIVE | Modo TEST = no hay cobros reales |
| `Correo · SMTP/Resend` | OK | No llegan los códigos de recuperación de contraseña |
| `Dominio público /health` | `{"status":"ok","version":"2.0.0"}` | Ver nivel 2.1 |
| `CloudFront AJENA` | Aviso informativo | Normal: es la landing, no se toca |
| `0 error(es)` | — | Revisa cada ERROR con los niveles siguientes |

### [APRENDE] Latencias de referencia (la voz tiene que sentirse rápida)

| Servicio | Normal | Preocupante | Causa típica |
|---|---|---|---|
| Upstash | < 20 ms | > 100 ms | La base no está en us-east-1 |
| Neon (conexión) | 100–300 ms | > 800 ms | Neon estaba suspendido (despierta en el primer uso) |
| Neon (consulta) | < 30 ms | > 100 ms | Consulta sin índice o base fría |
| OpenAI (metadatos) | < 500 ms | > 2 s | Red o incidente de OpenAI (status.openai.com) |
| Dominio /health | < 300 ms en caliente | > 3 s | Arranque en frío de Lambda (normal tras un rato sin uso) |

---

## Nivel 2 — Manual, servicio por servicio

### 2.1 DNS y dominio

```powershell
nslookup caseritoai.hameraidata.com
# Esperado: un CNAME a dXXXX.cloudfront.net (el de la API, NO d2hdlsfc51bo2o, que es la landing)
curl.exe -s https://caseritoai.hameraidata.com/health
# Esperado: {"status":"ok","version":"2.0.0"}
```

Si responde la landing o un 404 de GitHub Pages, alguien editó el CNAME `caseritoai` en Hostinger (ya pasó el 20-sep-2026). Vuelve a apuntarlo al dominio de la distribución que muestra `inventario`, en la línea "CloudFront (caseritoai.hameraidata.com)".

### 2.2 Lambdas

```powershell
aws lambda get-function-configuration --function-name caseritoai-api --query "{Estado:State,Ultima:LastUpdateStatus,Imagen:CodeSha256,Mem:MemorySize,Timeout:Timeout}"
aws lambda get-function-configuration --function-name caseritoai-ws  --query "{Estado:State,Ultima:LastUpdateStatus}"
$url = aws lambda get-function-url-config --function-name caseritoai-api --query FunctionUrl --output text
curl.exe -s "$($url)health"          # la Lambda directa, sin CloudFront
```

[APRENDE] Si la **Function URL** responde y el **dominio** no, el problema está en DNS o CloudFront. Si ninguno responde, está en la Lambda: mira los logs (§4).

### 2.3 Neon (base de datos)

- Panel: console.neon.tech → proyecto → **Monitoring**, para ver conexiones activas y si está *Idle* o *Active*.
- El nivel 1 ya hace `SELECT` y compara la migración actual con la del código.

### 2.4 Upstash (Redis, sesiones)

- Panel: console.upstash.com → base → **Data Browser**. Deberías ver claves `cai:sess:*` (sesiones activas) y `cai:rev:*` (sesiones revocadas).
- [APRENDE] Si Upstash cae, la app **no se cae**: cada request valida la sesión en Postgres. Solo se vuelve más lenta y el WebSocket deja de rechazar sesiones revocadas.

### 2.5 Tiempo real (WebSocket)

```powershell
aws dynamodb describe-table --table-name caseritoai-ws-connections --query "Table.{Estado:TableStatus,Items:ItemCount}"
aws apigatewayv2 get-apis --query "Items[?Name=='caseritoai-ws-api'].{Id:ApiId,Endpoint:ApiEndpoint}"
```

### 2.6 GitHub Actions

```powershell
gh run list -R hameaidata/caseritoai --limit 10        # últimas corridas: ✓ o X
gh workflow list -R hameaidata/caseritoai --all         # el cron debe estar "active", no "disabled_inactivity"
gh secret list -R hameaidata/caseritoai                 # nombres y fecha de actualización (nunca valores)
```

### 2.7 Google Play

Play Console → CaseritoAI → **Testing → Internal testing**: la última versión subida y su `versionCode`.

---

## Nivel 3 — Pruebas funcionales (con el celular)

Hazlas después de cada deploy importante. Para la prueba E necesitas **dos** celulares.

| # | Prueba | Resultado esperado | Qué comprueba |
|---|---|---|---|
| A | Iniciar sesión | Entra al panel | DNS, CloudFront, Lambda, Neon, `SECRET_KEY` |
| B | Registrar un fiado **por voz** | Aparecen los items con monto en unos 3 s | OpenAI (Whisper + GPT) |
| C | Registrar una venta | Se guarda y descuenta stock | Escritura en Neon |
| D | Con la app abierta en otro celular del mismo negocio, registrar una venta | El otro celular se actualiza **solo** | API Gateway WS, DynamoDB, `caseritoai-ws` |
| E | En el celular 1: cerrar sesión. En el celular 2 (misma cuenta): abrir cualquier pantalla | Sigue funcionando (solo se cerró el 1) | Logout por dispositivo |
| F | Cambiar la contraseña | Los **otros** dispositivos vuelven al login en la siguiente acción | Revocación v2 (Redis + Postgres) |
| G | Recuperar contraseña | Llega el correo con el código | SMTP / Resend |
| H | Ejecutar el cron a mano (`gh workflow run cron-suscripciones.yml -R hameaidata/caseritoai`) | La corrida termina en ✓ con HTTP 200 | `CRON_SECRET` y `API_URL` sincronizados |
| I | Pago (solo si el modo es TEST, con una tarjeta de prueba de Culqi) | Suscripción activa | Claves de Culqi efectivas |

---

## 4. Logs: dónde mirar cuando algo falla

```powershell
aws logs tail /aws/lambda/caseritoai-api --since 30m --follow          # en vivo
aws logs tail /aws/lambda/caseritoai-api --since 2h --filter-pattern "ERROR"
aws logs tail /aws/lambda/caseritoai-ws  --since 30m
```

| Texto en el log | Significado |
|---|---|
| `SECRET_KEY es obligatoria` | Falta la variable en esa Lambda. Ejecuta `sincronizar --aplicar` |
| `Redis no disponible al validar sesión` | Upstash lento o caído. La app sigue funcionando con Postgres |
| `No se pudieron revocar ... sesiones en Redis` | Fallo puntual de Redis. Se corrige solo en ≤ 15 min (TTL) |
| `Init Duration: XXXX ms` en `REPORT` | Arranque en frío; normal tras un rato sin uso |
| `Task timed out after 30.00 seconds` | Algo tardó demasiado: OpenAI o Neon despertando |

Para **errores del lado de la app**, abre en el celular: Menú → **Soporte**. Ahí se guardan los últimos 50 errores, incluidos los 401 con el endpoint.

---

## 5. Diagnóstico rápido por síntoma

| Síntoma en la app | Primer chequeo | Causa más común |
|---|---|---|
| "No pude conectarme al servidor" | §2.1 (dominio) | CNAME en Hostinger o CloudFront |
| Todos los usuarios vuelven al login | ¿Cambió `SECRET_KEY`? (huella en `verificar`) | Rotación de `SECRET_KEY` o variable faltante |
| Un usuario vuelve al login | Normal si lo expulsaron, cambió la contraseña o superó el límite de dispositivos | Revocación v2 funcionando |
| La voz no responde | `verificar` → líneas de OpenAI | Clave de OpenAI sin saldo o revocada |
| Los otros celulares no se actualizan solos | §2.5 y `inventario` | Variable `EXPO_PUBLIC_WS_URL` en el build, o `caseritoai-ws` sin `SECRET_KEY` |
| No llegan los correos de recuperación | `verificar` → línea de Correo | Contraseña de aplicación de Gmail revocada |
| Suscripciones vencidas siguen activas | §2.6 (cron "disabled") | GitHub desactivó el cron por inactividad |
