# CaseritoAI — Integraciones de infraestructura (v2)

Este documento explica **cómo se conecta el backend con cada servicio externo** (AWS, Neon, Upstash, OpenAI, Culqi y correo) y **cómo mantener sincronizadas sus credenciales**, sin copiar y pegar secretos a mano en varias consolas.

## 1. Archivos

| Archivo | Qué es | ¿Va a git? |
|---|---|---|
| `infra/aws/caseritoai-lambda-env.json` | **Fuente única** de variables de producción, con los valores reales. | ❌ Nunca (está en `.gitignore`) |
| `infra/aws/caseritoai-lambda-env.json.example` | Plantilla con todas las variables y su formato. | ✅ |
| `infra/scripts/caseritoai_infra.py` | Herramienta `verificar` / `sincronizar`. | ✅ |
| `infra/scripts/test_caseritoai_infra.py` | Tests de la herramienta, con AWS simulado (moto). | ✅ |
| `infra/aws/caseritoai-operador-policy.json` | Permisos IAM mínimos para quien ejecuta la herramienta. | ✅ |
| `infra/aws/caseritoai-ci-policy.json` | Permisos del usuario de GitHub Actions (deploy). | ✅ |

## 2. Mapa de servicios

| Servicio | Para qué | Variables | Dónde se usan | Dónde se obtiene la credencial |
|---|---|---|---|---|
| **Neon PostgreSQL** | Base de datos principal | `DATABASE_URL` | Lambda api · secret de GitHub (migraciones) | Neon → proyecto → *Connection string* → **Pooled** → formato `postgresql+asyncpg://…?ssl=require` |
| **Upstash Redis** | Caché de sesiones y revocación (v2) | `REDIS_URL`, `REDIS_TIMEOUT_SECONDS`, `SESSION_CACHE_TTL_SECONDS` | Lambda api **y** ws | Upstash → base (región **us-east-1**, la misma que Lambda) → *Connect* → `rediss://…` |
| **OpenAI** | Voz: Whisper-1 transcribe y GPT interpreta | `OPENAI_API_KEY` (respaldo) | Lambda api | platform.openai.com → API keys |
| **Culqi** | Cobro de suscripciones | `CULQI_PUBLIC_KEY`, `CULQI_SECRET_KEY` (respaldo) | Lambda api · secrets de GitHub (seed) | Panel Culqi → Desarrollo → API Keys (`pk_live_` / `sk_live_`) |
| **Correo** | Códigos para recuperar la contraseña | `RESEND_API_KEY` **o** `SMTP_*` | Lambda api | Resend → API Keys, o Gmail → contraseña de aplicación |
| **AWS Lambda** | Ejecuta la API y el WebSocket | `SECRET_KEY`, `DEBUG`, `CRON_SECRET`, `ENABLE_INTERNAL_SCHEDULER` | api (todas), ws (`SECRET_KEY`, `REDIS_URL`) | Generadas por ti (ver la plantilla) |
| **API Gateway WebSocket** | Avisos en tiempo real | `WS_MANAGEMENT_ENDPOINT` | Lambda api · variable `EXPO_PUBLIC_WS_URL` del build Android | API Gateway → API `caseritoai-ws-api` → stage `production` |
| **DynamoDB** | Conexiones WebSocket activas | `AWS_DYNAMODB_TABLE_CONEXIONES` (opcional) | api y ws | Tabla `caseritoai-ws-connections` |
| **GitHub Actions** | Deploy y cron | `API_URL`, `CRON_SECRET`, `DATABASE_URL`, `CULQI_*` | Secrets del repo | Los sincroniza la herramienta (`--github`) |

### Prioridad de claves de Culqi y OpenAI

El backend **lee primero la base de datos** (tabla `configuracion_sistema`, editable desde el panel de superadmin) y solo si ahí no hay una clave real usa la variable de entorno:

- **OpenAI:** clave del negocio → clave del sistema (BD) → `OPENAI_API_KEY`.
- **Culqi:** clave del sistema (BD) → `CULQI_*_KEY`. Los valores de siembra `pk_test_...` cuentan como vacíos.

Por eso `verificar` informa la **clave efectiva** y de dónde sale ("origen: BD" o "entorno"), y prueba esa.

> ⚠️ **Hallazgo (4-dic-2026):** en tu `caseritoai-lambda-env.json`, `CULQI_PUBLIC_KEY` y `CULQI_SECRET_KEY` son **placeholders sin llenar** (`COPIA_AQUI_TU_CULQI_…`). Si la BD tampoco tiene claves reales, **los pagos no funcionan**. `verificar` te lo confirma. Puedes cargar las claves en el panel de admin o en el archivo.

## 3. Flujo de trabajo

**Requisitos** (una sola vez):
1. El venv del backend: `pip install -r backend/requirements.txt` (trae asyncpg, redis, httpx y boto3).
2. AWS CLI configurado (`aws configure`) con un usuario que tenga `caseritoai-operador-policy.json`. **No uses el usuario de CI**: a propósito, no puede modificar variables.
3. Solo para `--github`: [GitHub CLI](https://cli.github.com) y `gh auth login`.

**Cada vez que cambies una credencial:**

```powershell
# 1. Edita infra\aws\caseritoai-lambda-env.json

# 2. Verifica formato y conexión real con cada servicio (no modifica nada)
python infra\scripts\caseritoai_infra.py verificar

# 3. Mira qué cambiaría en las Lambdas y en GitHub (simulación)
python infra\scripts\caseritoai_infra.py sincronizar --github

# 4. Aplica
python infra\scripts\caseritoai_infra.py sincronizar --aplicar --github
```

### Qué revisa `verificar`

| Servicio | Prueba | ¿Tiene costo o efectos? |
|---|---|---|
| Neon | Conexión TLS + `show server_version` + migración actual frente a la del código + claves efectivas + negocios que superan el límite de dispositivos | Solo lectura |
| Upstash | `PING` + `SET`/`GET`/`DEL` de una clave temporal + número de sesiones en caché | Una clave de prueba de 30 s |
| OpenAI | `GET /v1/models/{whisper-1, gpt-4o, gpt-4o-mini}` | Gratis (no genera tokens) |
| Culqi | `GET /v2/charges?limit=1` | Solo lectura; no cobra |
| Correo | Resend: `GET /domains`. SMTP: solo *login* | No envía correos |
| AWS | Identidad, estado de las dos Lambdas, tabla DynamoDB y API WebSocket | Solo lectura |
| Dominio | `GET https://caseritoai.hameraidata.com/health` | — |

Cada prueba muestra su **latencia en ms**. Como la app tiene que ser rápida, presta atención a dos cifras: una conexión a Neon de más de 800 ms suele indicar que la base estaba suspendida, y Upstash debería responder en pocos ms si está en us-east-1.

### Qué garantiza `sincronizar`

- **Simulación por defecto**: no escribe nada sin `--aplicar`.
- **Merge**: conserva las variables que la Lambda tiene y el archivo no. Para borrarlas, usa `--reemplazar`.
- **`caseritoai-ws` recibe solo lo que necesita**: `SECRET_KEY` y `REDIS_URL`, siempre con el mismo valor que en la API.
- **Los placeholders (`COPIA_AQUI_…`) nunca se suben.**
- **Bloquea el cambio de `SECRET_KEY`**, porque cerraría la sesión de todos los usuarios, salvo que agregues `--rotar-secret-key`.
- **Valida el límite de 4 KB** que tienen las variables de entorno en Lambda.
- **`--github`** escribe los secrets `DATABASE_URL`, `CULQI_*`, `CRON_SECRET` y `API_URL`, y la variable `EXPO_PUBLIC_WS_URL`. Los valores viajan por stdin, nunca por la línea de comandos. No toca las claves de AWS ni las de firma de Android.
- **Nunca imprime secretos**: solo una huella de 6 caracteres, que sirve para comparar sin revelar el valor.

## 4. Rotación de secretos

| Secreto | Procedimiento | Impacto |
|---|---|---|
| `CRON_SECRET` | Genéralo, ponlo en el archivo y ejecuta `sincronizar --aplicar --github` | Ninguno: la Lambda y GitHub quedan iguales en un solo paso |
| `DATABASE_URL` (password de Neon) | Resetea la contraseña en Neon, ponla en el archivo y ejecuta `sincronizar --aplicar --github` | Unos segundos de errores mientras se actualiza la Lambda |
| `REDIS_URL` | Resetea en Upstash y sincroniza | Ninguno: si Redis falla, el sistema cae a Postgres |
| `OPENAI_API_KEY`, Culqi | Mejor desde el panel de admin (BD), sin deploy. O en el archivo y sincronizar | Ninguno |
| `SECRET_KEY` | `sincronizar --aplicar --rotar-secret-key` | **Todos los usuarios deben volver a iniciar sesión** |
