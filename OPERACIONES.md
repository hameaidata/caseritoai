# Operaciones — CaseritoAI

Comandos para el día a día una vez que la infraestructura ya está desplegada:
ver logs, revisar el estado de cada servicio, relanzar/actualizar, hacer
rollback, y diagnosticar los problemas conocidos. Para **crear o eliminar**
recursos desde cero, ver [`README_DEPLOY.md`](./README_DEPLOY.md) (backend/AWS)
y [`README_DEPLOY_FRONTEND.md`](./README_DEPLOY_FRONTEND.md) (Android/Play Store).

**Sintaxis:** PowerShell (igual que `README_DEPLOY.md`). Requiere `aws sts
get-caller-identity` funcionando y, para las secciones de GitHub, la
[CLI `gh`](https://cli.github.com/) autenticada (`gh auth login`) — si no la
tienes instalada, cada sección también explica cómo hacer lo mismo desde la
web de GitHub.

```powershell
$env:AWS_REGION = "us-east-1"
$env:AWS_ACCOUNT_ID = (aws sts get-caller-identity --query Account --output text)
```

---

## 1. Verificar el estado de todo (chequeo rápido de salud)

Corre esto primero ante cualquier reporte de "la app no funciona" — en menos
de un minuto te dice cuál de las piezas está caída.

```powershell
# 1. Backend (Lambda + Function URL) responde
$FUNCTION_URL = aws lambda get-function-url-config --function-name caseritoai-api --query "FunctionUrl" --output text
curl.exe -s -w "`nHTTP %{http_code}`n" "$($FUNCTION_URL)health"
# Esperado: {"status":"ok","version":"1.0.0"}  HTTP 200

# 2. Dominio propio (CloudFront) responde igual
curl.exe -s -w "`nHTTP %{http_code}`n" https://caseritoai.hameraidata.com/health

# 3. Estado de la función Lambda principal (debe decir "Active" / "Successful")
aws lambda get-function --function-name caseritoai-api --query "[Configuration.State,Configuration.LastUpdateStatus,Configuration.LastModified]" --output table

# 4. Estado de la función Lambda de WebSocket
aws lambda get-function --function-name caseritoai-ws --query "[Configuration.State,Configuration.LastUpdateStatus,Configuration.LastModified]" --output table

# 5. API Gateway WebSocket existe y tiene stage "production"
aws apigatewayv2 get-apis --query "Items[?Name=='caseritoai-ws-api'].[ApiId,ApiEndpoint]" --output table

# 6. Tabla DynamoDB de conexiones activa
aws dynamodb describe-table --table-name caseritoai-ws-connections --query "Table.TableStatus" --output text

# 7. Últimos runs de CI/CD (deploy backend, cron, build Android)
gh run list --limit 10
```

Si el paso 1 falla pero el 3 dice "Active": el problema no es la función en
sí — revisa Neon/Upstash (pasos 8-9) o los logs (sección 2). Si el 2 falla
pero el 1 responde bien: el problema es CloudFront/DNS, no el backend (ver
`README_DEPLOY.md` §13.2).

```powershell
# 8. Neon (Postgres) — ¿la conexión responde? (requiere psql instalado)
psql "$env:DATABASE_URL_DEV" -c "select 1;"
# Nota: Neon "duerme" tras 5 min de inactividad — la primera conexión tras
# un rato sin tráfico puede tardar 1-3 segundos en despertar (normal, no es
# una caída).

# 9. Upstash (Redis) — desde el dashboard de Upstash (console.upstash.com)
# no hay CLI oficial simple; el dashboard muestra latencia/comandos en vivo
# y un botón "Connect" con un redis-cli de prueba embebido en el navegador.
```

---

## 2. Ver logs

### 2.1 Backend — CloudWatch (Lambda `caseritoai-api`)

```powershell
# Logs en vivo (tail) — Ctrl+C para salir
aws logs tail /aws/lambda/caseritoai-api --follow

# Últimos 15 minutos, sin seguir en vivo
aws logs tail /aws/lambda/caseritoai-api --since 15m

# Solo líneas con error/traceback
aws logs tail /aws/lambda/caseritoai-api --since 1h --filter-pattern "ERROR"
aws logs tail /aws/lambda/caseritoai-api --since 1h --filter-pattern "Traceback"

# Logs de un momento puntual (ej. un reporte de un usuario a las 14:32 hora Perú = 19:32 UTC)
aws logs tail /aws/lambda/caseritoai-api --since 2026-07-20T19:25:00 --until 2026-07-20T19:40:00
```

### 2.2 WebSocket — CloudWatch (Lambda `caseritoai-ws`)

```powershell
aws logs tail /aws/lambda/caseritoai-ws --follow
aws logs tail /aws/lambda/caseritoai-ws --since 30m --filter-pattern "ERROR"
```

### 2.3 API Gateway WebSocket (conexiones, no la Lambda en sí)

```powershell
# Requiere haber habilitado logging de acceso en el stage (no está activado
# por defecto en la sección 14.3 de README_DEPLOY.md). Si nunca se activó:
aws apigatewayv2 get-stages --api-id $env:WS_API_ID --query "Items[0].AccessLogSettings"
# Si sale null, no hay logs de acceso configurados — los únicos logs
# disponibles del lado WS son los de la Lambda (2.2), que sí registra cada
# connect/disconnect.
```

### 2.4 GitHub Actions (CI/CD)

```powershell
# Lista de los últimos runs, cualquier workflow
gh run list --limit 20

# Runs de un workflow específico
gh run list --workflow=deploy-caseritoai.yml --limit 10
gh run list --workflow=deploy-frontend-build.yml --limit 10
gh run list --workflow=cron-suscripciones.yml --limit 10

# Ver el log completo de un run puntual (usa el ID que sale en `gh run list`)
gh run view <RUN_ID> --log

# Ver solo el log de un job que falló
gh run view <RUN_ID> --log-failed
```

Sin `gh` CLI: **GitHub → pestaña Actions → elegir el workflow → elegir el
run → clic en el job → se expande cada step con su log.**

---

## 3. Relanzar / redesplegar

### 3.1 Backend — redeploy manual sin esperar un push a `main`

El deploy normal es automático (push a `main` que toque `backend/**`
dispara `deploy-caseritoai.yml`). Para forzar un redeploy sin cambiar
código (ej. tras arreglar un secret o una variable de entorno):

```powershell
gh workflow run deploy-caseritoai.yml
# o desde la web: Actions → "Deploy CaseritoAI a AWS Lambda" → "Run workflow"

# Seguir el run recién disparado
gh run watch
```

### 3.2 Backend — actualizar solo el código de la función (sin pasar por CI)

Útil si ya tienes una imagen en ECR (por ejemplo, quieres re-aplicar la
imagen `:latest` sin rebuildear):

```powershell
aws lambda update-function-code --function-name caseritoai-api --image-uri "$($env:AWS_ACCOUNT_ID).dkr.ecr.$($env:AWS_REGION).amazonaws.com/caseritoai-api:latest" --publish
aws lambda wait function-updated --function-name caseritoai-api

# No olvides la función de WebSocket si el cambio la afecta (comparte imagen):
aws lambda update-function-code --function-name caseritoai-ws --image-uri "$($env:AWS_ACCOUNT_ID).dkr.ecr.$($env:AWS_REGION).amazonaws.com/caseritoai-api:latest" --publish
aws lambda wait function-updated --function-name caseritoai-ws
```

### 3.3 Rollback a una versión anterior

Cada imagen queda en ECR taggeada con el SHA del commit del deploy. Para
volver atrás sin esperar un build nuevo:

```powershell
# Ver los tags disponibles (SHAs) en ECR, más recientes primero
aws ecr describe-images --repository-name caseritoai-api --query "sort_by(imageDetails,& imagePushedAt)[-15:].[imageTags[0],imagePushedAt]" --output table

aws lambda update-function-code --function-name caseritoai-api --image-uri "$($env:AWS_ACCOUNT_ID).dkr.ecr.$($env:AWS_REGION).amazonaws.com/caseritoai-api:<sha_anterior>" --publish
aws lambda wait function-updated --function-name caseritoai-api
```

**Ojo:** el rollback de código NO revierte migraciones de base de datos. Si
el problema viene de una migración (no solo de código), el rollback de
imagen no alcanza — hay que evaluar una migración de reversión (`alembic
downgrade`) por separado, con cuidado.

### 3.4 Reiniciar sin cambiar código

Lambda no tiene "restart" — no hay proceso persistente que reiniciar. Si
sospechas de un estado colgado (ej. una conexión de base de datos zombie
dentro de un contenedor "caliente" reusado entre invocaciones), la forma de
forzar contenedores nuevos es publicar una nueva versión con la misma
imagen:

```powershell
aws lambda update-function-configuration --function-name caseritoai-api --description "restart $(Get-Date -Format o)"
aws lambda wait function-updated --function-name caseritoai-api
```

(Cambiar cualquier campo de configuración, aunque sea la descripción,
fuerza a Lambda a reciclar los contenedores en la próxima invocación.)

### 3.5 Frontend — build nativo y submit a Play Store

```powershell
gh workflow run deploy-frontend-build.yml
gh run watch
```

Sin `gh`: **Actions → "CaseritoAI Frontend — build nativo y submit a Play
Store" → Run workflow.** El `.aab` firmado queda también como artefacto
descargable del run (30 días de retención) por si el submit automático a
Play falla o el secret de Google aún no está configurado.

**Nota:** no existe un pipeline de OTA (EAS Update) activo — se retiró
deliberadamente (commit `c16bc97`, "todo por Play Store"). Cualquier cambio,
aunque sea solo de JS/textos, requiere este build nativo completo (~15-20
min) y pasar por Internal testing / producción en Play Console. No intentes
`eas update` esperando que llegue a usuarios — no hay nada del lado del
cliente escuchando ese canal hoy.

### 3.6 Cron de vencimientos — disparo manual

```powershell
gh workflow run cron-suscripciones.yml
# o directo contra el endpoint, sin pasar por GitHub Actions:
$FUNCTION_URL = aws lambda get-function-url-config --function-name caseritoai-api --query "FunctionUrl" --output text
curl.exe -s -X POST "$($FUNCTION_URL)api/v1/cron/revisar-suscripciones" -H "X-Cron-Secret: TU_CRON_SECRET"
# Esperado: {"status":"ok"}
```

---

## 4. Base de datos (Neon / Alembic)

```powershell
# Conectarse directo a Neon (usa el connection string SIN "-pooler" para
# sesiones interactivas largas; el "-pooler" es solo para la app)
psql "postgresql://usuario:password@ep-xxx.us-east-1.aws.neon.tech/caseritoai?sslmode=require"

# Ver el estado de migraciones aplicadas vs. las del repo (desde el backend, local)
cd backend
alembic current
alembic history --verbose | head -20

# Aplicar migraciones manualmente contra Neon (normalmente ya lo hace el
# workflow de deploy — solo para debug puntual)
$env:DATABASE_URL = "postgresql+asyncpg://...?ssl=require"
alembic upgrade head

# Revertir la última migración (con mucho cuidado — evalúa impacto antes)
alembic downgrade -1
```

**Backups:** Neon mantiene *point-in-time restore* nativo (recuperar a
cualquier segundo dentro de la ventana de retención de tu plan) desde su
propio dashboard (console.neon.tech → proyecto → Backup/Restore) — no hace
falta ni existe hoy un script de `pg_dump` propio corriendo en producción
(`infra/prod/backup.sh` pertenece al plan alternativo de Hetzner, no
desplegado, ver §2 del README).

---

## 5. Variables de entorno / secretos

```powershell
# Ver qué variables tiene configuradas la función AHORA (sin exponer valores
# si son sensibles, revisa primero con --query en vez de --output json crudo)
aws lambda get-function-configuration --function-name caseritoai-api --query "Environment.Variables" --output json

# Actualizar TODAS las variables de una (reemplaza el bloque completo — ver
# advertencia en README_DEPLOY.md §14.4, esto NO hace merge)
Copy-Item infra/aws/caseritoai-lambda-env.json.example infra/aws/caseritoai-lambda-env.json   # solo si no existe aún
# edita infra/aws/caseritoai-lambda-env.json con los valores reales, luego:
aws lambda update-function-configuration --function-name caseritoai-api --environment file://infra/aws/caseritoai-lambda-env.json
aws lambda wait function-updated --function-name caseritoai-api

# Secrets de GitHub Actions — listar cuáles existen (no muestra el valor)
gh secret list
gh variable list

# Actualizar un secret puntual
gh secret set CULQI_SECRET_KEY
```

---

## 6. Diagnóstico de problemas conocidos

| Síntoma | Causa probable | Solución |
|---|---|---|
| Function URL responde `403 Forbidden` con `AuthType: NONE` | Falta el segundo permiso `lambda:InvokeFunction` (exigido desde oct. 2025 además del de `InvokeFunctionUrl`) | `README_DEPLOY.md` §5 — repetir el segundo `add-permission` |
| Deploy falla con `InvalidParameterValueException: image manifest ... not supported` | La imagen se buildeó sin `--provenance=false --sbom=false` | Rebuild con esos flags (ya están en `deploy-caseritoai.yml`; si falla igual, revisar que el runner no tenga una versión vieja de buildx cacheada) |
| CloudFront devuelve `{"Message":null}` en vez del health check | `OriginRequestPolicyId` mal configurado (debe ser `Managed-AllViewerExceptHostHeader`, no `Managed-AllViewer`) | `README_DEPLOY.md` §13.2 — comando de corrección in-place incluido ahí |
| Workflow de GitHub Actions se queda "Waiting for a runner to pick up this job" varios minutos | Cola de runners compartidos de GitHub (más común en horas pico UTC) o límite de minutos del plan agotado | Revisar `gh api /repos/{owner}/{repo}/actions/billing/usage` o Settings → Billing → Actions; si no es límite de cuota, esperar — no es un problema del repo |
| Build de Android falla con `Permission denied` en `./gradlew` | El repo se commiteó desde Windows, que no preserva el bit `+x` de git | Ya mitigado en `deploy-frontend-build.yml` (`chmod +x ./gradlew` explícito) — si aparece en otro workflow nuevo, agregar el mismo step |
| Submit a Play Store se omite (step gris) | `GOOGLE_SERVICE_ACCOUNT_KEY` no configurado, o el service account no tiene el permiso "Lanzar aplicaciones en canales de pruebas" en Play Console | Revisar `gh secret list` y Play Console → Usuarios y permisos (`README_DEPLOY_FRONTEND.md`) |
| Neon tarda 1-3s en la primera consulta tras un rato inactivo | Comportamiento normal — Neon autosuspende el cómputo en reposo | No es un bug; si tarda **mucho más** (>10s) o falla, sí investigar la connection string (`-pooler`, `ssl=require`) |
| Cambios de JS/texto no llegan a usuarios sin nuevo build | No hay pipeline OTA activo (retirado, ver §3.5) | Correr `deploy-frontend-build.yml` — no hay atajo |
| `alembic upgrade head` no ve una columna nueva del modelo | `create_all()` (modo `DEBUG`) crea tablas nuevas pero nunca altera columnas existentes | Escribir y aplicar una migración real de Alembic para ese campo — no basta con solo cambiar el modelo (ver README.md §12) |

---

## 7. Orden de escalamiento ante una caída total

1. Sección 1 (chequeo rápido) para ubicar cuál pieza falló.
2. Sección 2 (logs) de la pieza identificada.
3. Si es un deploy reciente el sospechoso: sección 3.3 (rollback) antes que
   debuggear en caliente — restaura el servicio primero, investiga después.
4. Si es Neon/Upstash (fuera de AWS): revisar sus propios dashboards
   (console.neon.tech / console.upstash.com) — no hay CLI de AWS que los
   cubra, son servicios externos.
5. Si nada de lo anterior aplica y sospechas de la infraestructura misma
   (no solo del código): `README_DEPLOY.md` tiene el comando de creación
   **y** eliminación de cada recurso, uno al lado del otro — se puede
   recrear una pieza puntual (ej. solo la Function URL) sin tocar el resto.
