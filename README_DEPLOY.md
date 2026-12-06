# Despliegue a producción — CaseritoAI

Guía completa para desplegar el backend de CaseritoAI en AWS bajo un modelo
**pago por uso** (nada corre, nada se cobra, hasta que llega tráfico real),
con CI/CD automático desde GitHub cuando se hace push a `main`.

**Formato de esta guía: cada comando que crea un recurso va seguido
inmediatamente de su comando de eliminación exacto.** Así puedes levantar
todo, probarlo, y dejarlo limpio sin tocar nada más de tu cuenta de AWS —
cada `delete`/`remove` referencia el nombre exacto (`caseritoai-api`,
`caseritoai-lambda-execution-role`, `caseritoai-ci-deploy`) que su `create`
correspondiente acaba de generar. Ninguno usa wildcards ni acciones masivas.

**Todos los comandos están en sintaxis PowerShell** (es lo que usas en tu
terminal). Si alguna vez copias un comando de una fuente en bash, recuerda
las diferencias clave: `$var = valor` en vez de `export var=valor` / `var=$(...)`,
y `curl.exe` explícito en vez de `curl` (que en PowerShell es un alias de
`Invoke-WebRequest` con banderas distintas).

## Arquitectura

```
                    push a main
                        │
                        ▼
              ┌──────────────────┐
              │  GitHub Actions   │  build imagen → push a ECR →
              │  (solo main)      │  migraciones → deploy Lambda
              └─────────┬─────────┘
                        │
                        ▼
              ┌──────────────────┐
              │  Amazon ECR       │  repo: caseritoai-api
              │  (registro imagen)│
              └─────────┬─────────┘
                        │
                        ▼
              ┌──────────────────┐        ┌──────────────────┐
              │  AWS Lambda       │───────▶│  Neon (Postgres)  │
              │  caseritoai-api   │        │  externo, pago    │
              │  + Function URL   │        │  por cómputo activo│
              │  (HTTPS incluido) │        └──────────────────┘
              └─────────┬─────────┘
                        │              ┌──────────────────┐
                        └─────────────▶│  Upstash (Redis)  │
                                       │  externo, pago      │
                                       │  por comando         │
                                       └──────────────────┘

              GitHub Actions (cron diario, 9am Perú)
                    │
                    ▼
      POST /api/v1/cron/revisar-suscripciones (Function URL)
```

**Por qué esta combinación y no otra:**

- **AWS Lambda + Function URL** (no App Runner, no EC2): es la única opción
  de AWS que factura por milisegundo de ejecución real y escala a cero de
  verdad. App Runner mantiene una capacidad mínima corriendo todo el tiempo
  aunque nadie use la app — no cumple el objetivo de "pagar solo por uso".
- **Neon y Upstash quedan fuera de AWS**: la base de datos (Postgres) y el
  caché (Redis) son servicios externos, separados del cómputo — si el
  backend se cae, los datos ni se enteran.
- **Function URL en vez de API Gateway**: HTTPS automático sin costo extra
  ni certificados que gestionar. (Dominio propio
  `caseritoai.hameraidata.com`: ver sección 13 — requiere CloudFront
  delante, se agrega una vez que la Lambda ya responda bien con su URL por
  defecto.)

---

## 0. Prerrequisitos

```powershell
aws sts get-caller-identity     # confirma que tu AWS CLI ya está autenticado
docker --version                # confirma que Docker está corriendo
```

Define estas variables — las vas a usar en cada paso siguiente. Solo valen
dentro de la misma ventana de PowerShell; si la cierras, vuelve a correr esto:

```powershell
$env:AWS_REGION = "us-east-1"
$env:AWS_ACCOUNT_ID = (aws sts get-caller-identity --query Account --output text)
```

Cuentas externas que ya deberías tener creadas (Neon y Upstash — cubierto en
los mensajes anteriores de esta conversación, no se repite acá).

---

## 1. Repositorio de imágenes (ECR)

**Crear:**

```powershell
aws ecr create-repository --repository-name caseritoai-api --image-scanning-configuration scanOnPush=true --region $env:AWS_REGION --tags Key=Project,Value=caseritoai
```

**Eliminar** (borra el repo y todas las imágenes dentro, gracias a `--force`):

```powershell
aws ecr delete-repository --repository-name caseritoai-api --force --region $env:AWS_REGION
```

---

## 2. Build y push de la primera imagen

Lambda exige que la función ya tenga una imagen válida en ECR antes de poder
crearla — este primer build lo haces tú a mano, los siguientes los hace CI/CD.

**Crear (build + push):**

```powershell
cd backend

aws ecr get-login-password --region $env:AWS_REGION | docker login --username AWS --password-stdin "$($env:AWS_ACCOUNT_ID).dkr.ecr.$($env:AWS_REGION).amazonaws.com"

# --provenance=false --sbom=false son obligatorios: el builder buildx de
# Docker moderno genera por defecto un manifiesto formato OCI con metadata
# de procedencia/SBOM adjunta. Lambda SOLO acepta el formato clásico Docker
# v2 — sin estos dos flags, "aws lambda create-function"/"update-function-code"
# falla con "InvalidParameterValueException: image manifest ... not supported".
docker build --provenance=false --sbom=false -f Dockerfile.lambda -t "$($env:AWS_ACCOUNT_ID).dkr.ecr.$($env:AWS_REGION).amazonaws.com/caseritoai-api:init" .

docker push "$($env:AWS_ACCOUNT_ID).dkr.ecr.$($env:AWS_REGION).amazonaws.com/caseritoai-api:init"

cd ..
```

**Eliminar solo esta imagen puntual** (sin borrar el repo completo — útil si
quieres limpiar un build de prueba pero seguir usando el repositorio):

```powershell
aws ecr batch-delete-image --repository-name caseritoai-api --image-ids imageTag=init --region $env:AWS_REGION
```

(Si en cambio quieres borrar todo el repo, usa el comando de eliminación del
paso 1 — ese ya se lleva cualquier imagen que haya adentro.)

---

## 3. Rol de ejecución de Lambda

Es el rol que la función asume en tiempo de ejecución — solo necesita
permiso para escribir logs a CloudWatch.

**Crear:**

```powershell
aws iam create-role --role-name caseritoai-lambda-execution-role --assume-role-policy-document file://infra/aws/caseritoai-lambda-trust-policy.json --tags Key=Project,Value=caseritoai

aws iam attach-role-policy --role-name caseritoai-lambda-execution-role --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

**Eliminar** (primero desasociar la policy — IAM no deja borrar un rol con
policies todavía adjuntas):

```powershell
aws iam detach-role-policy --role-name caseritoai-lambda-execution-role --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole

aws iam delete-role --role-name caseritoai-lambda-execution-role
```

---

## 4. Función Lambda

**Crear:**

```powershell
aws lambda create-function --function-name caseritoai-api --package-type Image --code ImageUri="$($env:AWS_ACCOUNT_ID).dkr.ecr.$($env:AWS_REGION).amazonaws.com/caseritoai-api:init" --role "arn:aws:iam::$($env:AWS_ACCOUNT_ID):role/caseritoai-lambda-execution-role" --timeout 30 --memory-size 512 --architectures x86_64 --tags Project=caseritoai

aws lambda wait function-active --function-name caseritoai-api
```

**Eliminar:**

```powershell
aws lambda delete-function --function-name caseritoai-api
```

**Nota:** borrar la función NO borra su log group de CloudWatch
(`/aws/lambda/caseritoai-api`) — ese se crea solo, automáticamente, en la
primera invocación (no hay un comando "create" para él). Su eliminación va
en el paso 6.

---

## 5. Function URL (HTTPS público)

**Crear** (config del URL + permiso explícito para invocarlo):

```powershell
# El CORS va en un archivo aparte (infra/aws/caseritoai-function-url-cors.json)
# en vez de JSON en línea — en PowerShell, pasarle JSON inline a un ejecutable
# externo como "aws" hace que se coma las comillas dobles internas y el
# parseo falla ("Invalid JSON"). Con file:// se evita el problema de raíz.
aws lambda create-function-url-config --function-name caseritoai-api --auth-type NONE --cors file://infra/aws/caseritoai-function-url-cors.json

aws lambda add-permission --function-name caseritoai-api --statement-id caseritoai-public-url --action lambda:InvokeFunctionUrl --principal "*" --function-url-auth-type NONE

# Desde octubre 2025 AWS exige un SEGUNDO statement además del de arriba —
# sin este, la Function URL responde "403 Forbidden" aunque el AuthType sea
# NONE y el primer permiso esté bien. La consola de Lambda (pestaña "URL de
# la función") avisa exactamente esto si falta.
aws lambda add-permission --function-name caseritoai-api --statement-id caseritoai-public-invoke --action lambda:InvokeFunction --principal "*" --invoked-via-function-url

# Guarda esta URL — es tu API_URL para el frontend y el cron de GitHub Actions
aws lambda get-function-url-config --function-name caseritoai-api --query "FunctionUrl" --output text
```

**Eliminar** (en orden inverso — primero los permisos, luego la config del URL):

```powershell
aws lambda remove-permission --function-name caseritoai-api --statement-id caseritoai-public-invoke

aws lambda remove-permission --function-name caseritoai-api --statement-id caseritoai-public-url

aws lambda delete-function-url-config --function-name caseritoai-api
```

---

## 6. Log group de CloudWatch

No hay un paso de "creación" manual — Lambda lo crea solo la primera vez que
la función corre. Solo necesitas su comando de eliminación cuando quieras
limpiar todo:

```powershell
aws logs delete-log-group --log-group-name /aws/lambda/caseritoai-api
```

---

## 7. Variables de entorno de la función

Esto modifica la configuración de la función que ya creaste en el paso 4 —
no es un recurso aparte, así que no tiene un "eliminar" propio (se borra
solo con `delete-function` del paso 4).

Igual que con el CORS del paso 5, esto va en un archivo aparte
(`infra/aws/caseritoai-lambda-env.json`) en vez de JSON inline — el mismo
problema de comillas de PowerShell aplica acá, y además así nunca queda un
secreto real pegado directo en tu terminal/historial de comandos. Ese
archivo específico está en `.gitignore` (nunca se sube a GitHub); el que sí
se versiona es `infra/aws/caseritoai-lambda-env.json.example`, con
placeholders — cópialo una vez a `caseritoai-lambda-env.json` y rellena tus
valores reales.

```powershell
aws lambda update-function-configuration --function-name caseritoai-api --environment file://infra/aws/caseritoai-lambda-env.json
```

Recuerda: `DATABASE_URL` con el connection string **pooled** de Neon
(host con `-pooler`), formato `postgresql+asyncpg://...?ssl=require` (no
`postgresql://` ni `sslmode=require`); y `REDIS_URL` con **`rediss://`**
(dos "s", TLS) — no `redis://` sin cifrar, que Upstash no acepta en el
puerto 6379 público.

---

## 8. Usuario de CI/CD para GitHub Actions

Permisos únicamente sobre el repo ECR y la función Lambda de CaseritoAI —
nada más de tu cuenta.

**Crear:**

```powershell
aws iam create-user --user-name caseritoai-ci-deploy --tags Key=Project,Value=caseritoai

aws iam put-user-policy --user-name caseritoai-ci-deploy --policy-name caseritoai-ci-deploy-policy --policy-document file://infra/aws/caseritoai-ci-policy.json

aws iam create-access-key --user-name caseritoai-ci-deploy
```

El último comando imprime `AccessKeyId` y `SecretAccessKey` — cópialos ahora,
Amazon no los vuelve a mostrar.

**Eliminar** (en orden inverso — access key, luego policy, luego el usuario):

```powershell
# Opción A — manual: revisa qué access keys tiene y borra la que corresponda
aws iam list-access-keys --user-name caseritoai-ci-deploy
aws iam delete-access-key --user-name caseritoai-ci-deploy --access-key-id AKIA_TU_ID_REAL_AQUI

# Opción B — automático: borra TODAS las access keys de este usuario puntual
# (solo afecta a caseritoai-ci-deploy, ningún otro usuario IAM)
aws iam list-access-keys --user-name caseritoai-ci-deploy --query "AccessKeyMetadata[].AccessKeyId" --output text |
  ForEach-Object { $_ -split "\s+" } |
  ForEach-Object { if ($_ -ne "") { aws iam delete-access-key --user-name caseritoai-ci-deploy --access-key-id $_ } }

aws iam delete-user-policy --user-name caseritoai-ci-deploy --policy-name caseritoai-ci-deploy-policy

aws iam delete-user --user-name caseritoai-ci-deploy
```

---

## 9. Secrets en GitHub

**Settings → Secrets and variables → Actions → New repository secret**

| Secret | Valor |
|---|---|
| `AWS_ACCESS_KEY_ID` | del paso 8 |
| `AWS_SECRET_ACCESS_KEY` | del paso 8 |
| `AWS_REGION` | ej. `us-east-1` |
| `DATABASE_URL` | connection string pooled de Neon |
| `CULQI_PUBLIC_KEY` | clave pública de Culqi |
| `CULQI_SECRET_KEY` | clave secreta de Culqi |
| `API_URL` | el Function URL del paso 5 (para `cron-suscripciones.yml`) |
| `CRON_SECRET` | el mismo valor puesto en el paso 7 |

Con esto, cualquier push a `main` que toque `backend/**` dispara
`.github/workflows/deploy-caseritoai.yml` automáticamente. **Solo `main`
despliega** — el trigger del workflow está limitado explícitamente a
`branches: [main]`.

El cron diario de vencimientos (`.github/workflows/cron-suscripciones.yml`)
ya existe — solo falta que su secret `API_URL` apunte a este Function URL.

---

## 10. Verificación

```powershell
$FUNCTION_URL = aws lambda get-function-url-config --function-name caseritoai-api --query "FunctionUrl" --output text

# curl.exe (con extensión .exe explícita) llama al curl real de Windows, no
# al alias de PowerShell hacia Invoke-WebRequest — ese alias no acepta -X ni
# -H de la misma forma, así que sin el ".exe" estos comandos fallarían.
curl.exe -s "$($FUNCTION_URL)health"
# Esperado: {"status":"ok","version":"1.0.0"}

curl.exe -s -X POST "$($FUNCTION_URL)api/v1/cron/revisar-suscripciones" -H "X-Cron-Secret: TU_CRON_SECRET"
# Esperado: {"status":"ok"}
```

---

## 11. Rollback

Cada imagen queda en ECR taggeada con el SHA del commit tras el primer
deploy de CI/CD. Para volver a una versión anterior sin esperar un build
nuevo:

```powershell
aws lambda update-function-code --function-name caseritoai-api --image-uri "$($env:AWS_ACCOUNT_ID).dkr.ecr.$($env:AWS_REGION).amazonaws.com/caseritoai-api:<sha_anterior>" --publish
```

---

## 12. Costos esperados

| Componente | Modelo | Costo en reposo | Costo con tráfico |
|---|---|---|---|
| Lambda + Function URL | por invocación + GB-segundo | $0 | Primeras 1M invocaciones/mes gratis siempre |
| Neon | por CU-hora de cómputo activo | $0 (autosuspende a 5 min) | Incluido en 100 CU-horas/mes gratis |
| Upstash | por comando ejecutado | $0 | Incluido en 500,000 comandos/mes gratis |
| ECR | por GB almacenado | Centavos/mes | Igual |
| GitHub Actions | por minuto de CI | Gratis (2,000 min/mes privado) | Igual |
| CloudFront (dominio propio) | por GB transferido + solicitudes | $0 | 1TB/mes gratis los primeros 12 meses de la cuenta AWS, luego centavos por GB a este volumen de piloto |
| ACM (certificado) | — | $0 | Siempre gratis con CloudFront |
| DynamoDB (conexiones WS) | on-demand, por lectura/escritura | $0 | Incluido en el free tier permanente (25GB + 200M solicitudes/mes) a este volumen |
| API Gateway WebSocket | por mensaje + minuto de conexión | $0 | Primeros 1M mensajes/mes gratis siempre; sin tráfico, $0 |
| Lambda `caseritoai-ws` | por invocación (solo connect/disconnect) | $0 | Comparte el mismo free tier de 1M invocaciones/mes que `caseritoai-api` |

El único costo real y constante es OpenAI (pago por uso de Whisper/GPT),
independiente de esta infraestructura.

---

## 13. Dominio propio (`caseritoai.hameraidata.com`)

`hameraidata.com` ya aloja tu página web — por eso la API usa un
**subdominio** dedicado (`caseritoai.hameraidata.com`), nunca el dominio raíz.

Lambda Function URL no soporta dominios personalizados de forma nativa.
Se resuelve con CloudFront delante (gratis en el tier de uso de este
proyecto — ver costos al final) + un certificado ACM en `us-east-1`
(obligatorio para CloudFront, sin importar en qué región esté tu Lambda) +
un registro CNAME en el proveedor DNS donde administras `hameraidata.com`.

Antes de empezar, confirma que la Function URL cruda ya responde bien
(sección 8 — `curl` al `.on.aws` directo) — así no depuras DNS/CloudFront y
el backend al mismo tiempo.

### 13.1. Certificado ACM (en us-east-1, aunque tu Lambda esté en otra región)

**Crear y pedir validación por DNS:**

```powershell
$cert = aws acm request-certificate --domain-name caseritoai.hameraidata.com --validation-method DNS --region us-east-1 | ConvertFrom-Json
$env:CERT_ARN = $cert.CertificateArn
echo $env:CERT_ARN
```

**Obtener el registro CNAME que Amazon pide para validar que el dominio es
tuyo:**

```powershell
$validacion = aws acm describe-certificate --certificate-arn $env:CERT_ARN --region us-east-1 | ConvertFrom-Json
$validacion.Certificate.DomainValidationOptions[0].ResourceRecord
```

Copia el `Name` y `Value` que imprime esto y agrégalos como registro
**CNAME** en el panel DNS donde administras `hameraidata.com`.

**Si usas Hostinger (hPanel):**

1. hPanel → **Dominios** → `hameraidata.com` → **Administrar** → **DNS /
   Nameservers** (Editor de zona DNS).
2. **Añadir registro** → tipo **CNAME**.
3. **Nombre**: Hostinger ya agrega `.hameraidata.com` solo — no lo repitas.
   El `Name` que imprime `describe-certificate` viene completo (ej.
   `_a79865eb4cd1a6ab990a45779b4e0b96.caseritoai.hameraidata.com.`);
   pega solo la parte de antes de `.hameraidata.com`, es decir
   `_a79865eb4cd1a6ab990a45779b4e0b96.caseritoai`.
4. **Apunta a / Target**: pega el `Value` completo tal cual lo imprime AWS
   (algo como `_xxxxx.yyyyy.acm-validations.aws.`, con el punto final —
   Hostinger lo acepta igual).
5. TTL: deja el valor por defecto (14400).
6. **Añadir registro** / Guardar.

**Prueba:** espera a que valide (Hostinger dice hasta 24h para propagar,
en la práctica suele ser minutos; en otros proveedores también varía):

```powershell
aws acm wait certificate-validated --certificate-arn $env:CERT_ARN --region us-east-1
echo "Certificado validado."
```

Si el comando no termina en varios minutos, revisa que el CNAME de
validación quedó escrito exactamente igual (sin comillas ni punto final de
más) en tu DNS.

**Eliminar** (solo si vas a desarmar todo):

```powershell
aws acm delete-certificate --certificate-arn $env:CERT_ARN --region us-east-1
```

---

### 13.2. Distribución de CloudFront (Function URL → dominio propio)

```powershell
Copy-Item infra/aws/caseritoai-cloudfront-distribution.json.example infra/aws/caseritoai-cloudfront-distribution.json
```

Edita `infra/aws/caseritoai-cloudfront-distribution.json` y reemplaza:

- `CallerReference`: cualquier string único (ej. `caseritoai-2026-07-11`) —
  CloudFront lo usa para detectar reintentos duplicados, no para nada más.
- `DomainName` (dentro de `Origins.Items[0]`): el dominio de tu Function
  URL **sin** `https://` ni `/` final — ej.
  `33ca5a562ropb27jtyez3d3ore0ftsjc.lambda-url.us-east-1.on.aws` (lo
  obtienes con el comando de la sección 8, o de nuevo aquí:
  `aws lambda get-function-url-config --function-name caseritoai-api --query 'FunctionUrl' --output text`).
- `ACMCertificateArn`: el valor de `$env:CERT_ARN` del paso anterior.

Este archivo queda en `.gitignore` (no se commitea — tiene el dominio real
de tu Function URL, aunque no es secreto per se, es específico de tu cuenta).

**Crear la distribución:**

```powershell
$dist = aws cloudfront create-distribution --distribution-config file://infra/aws/caseritoai-cloudfront-distribution.json | ConvertFrom-Json
$env:CLOUDFRONT_DOMAIN = $dist.Distribution.DomainName
$env:CLOUDFRONT_DIST_ID = $dist.Distribution.Id
echo "Distribución: $env:CLOUDFRONT_DIST_ID -> $env:CLOUDFRONT_DOMAIN"
```

**Prueba (antes de tocar DNS):** espera a que quede "Deployed" (10-20 min
la primera vez) y pruébala directo por su dominio `*.cloudfront.net`, sin
pasar todavía por `caseritoai.hameraidata.com`:

```powershell
aws cloudfront wait distribution-deployed --id $env:CLOUDFRONT_DIST_ID
curl.exe "https://$env:CLOUDFRONT_DOMAIN/health"
```

Debe responder lo mismo que la Function URL cruda:
`{"status":"ok","version":"1.0.0"}`. Si falla acá, el problema es
CloudFront/origin — resuélvelo antes de tocar DNS.

**Si en vez de eso te devuelve `{"Message":null}`:** es un bug conocido de
poner Lambda Function URL detrás de CloudFront. La plantilla ya usa la
política correcta (`OriginRequestPolicyId:
b689b0a8-53d0-40ab-baf2-68738e2966ac`, "Managed-AllViewerExceptHostHeader"),
pero si en algún momento la cambias a `Managed-AllViewer`
(`216adef6-5c7f-47e4-b989-5492eafa07d3`), vuelve a pasar: esa política
reenvía el header `Host` original del visitante hacia el origin, y Lambda
Function URL rechaza cualquier request cuyo `Host` no coincida con su
propio dominio `*.lambda-url...on.aws`. La versión "ExceptHostHeader"
reenvía todo lo demás pero deja que CloudFront le mande a Lambda el `Host`
correcto.

Para corregirlo sin recrear la distribución (actualiza in-place):

```powershell
$actual = aws cloudfront get-distribution-config --id $env:CLOUDFRONT_DIST_ID | ConvertFrom-Json
$dcfg = $actual.DistributionConfig
$dcfg.DefaultCacheBehavior.OriginRequestPolicyId = "b689b0a8-53d0-40ab-baf2-68738e2966ac"
$dcfg | ConvertTo-Json -Depth 20 | Set-Content infra/aws/caseritoai-cloudfront-distribution-fix.json
aws cloudfront update-distribution --id $env:CLOUDFRONT_DIST_ID --distribution-config file://infra/aws/caseritoai-cloudfront-distribution-fix.json --if-match $actual.ETag
aws cloudfront wait distribution-deployed --id $env:CLOUDFRONT_DIST_ID
curl.exe "https://$env:CLOUDFRONT_DOMAIN/health"
```

**Eliminar** (CloudFront exige deshabilitarla primero y esperar a que
termine ese cambio antes de poder borrarla):

```powershell
$dist = aws cloudfront get-distribution --id $env:CLOUDFRONT_DIST_ID | ConvertFrom-Json
$config = $dist.Distribution.DistributionConfig
$config.Enabled = $false
$config | ConvertTo-Json -Depth 20 | Set-Content infra/aws/caseritoai-cloudfront-distribution-disable.json
aws cloudfront update-distribution --id $env:CLOUDFRONT_DIST_ID --distribution-config file://infra/aws/caseritoai-cloudfront-distribution-disable.json --if-match $dist.ETag
aws cloudfront wait distribution-deployed --id $env:CLOUDFRONT_DIST_ID
$etag = (aws cloudfront get-distribution --id $env:CLOUDFRONT_DIST_ID | ConvertFrom-Json).ETag
aws cloudfront delete-distribution --id $env:CLOUDFRONT_DIST_ID --if-match $etag
```

---

### 13.3. Registro DNS final

En el mismo panel DNS de `hameraidata.com` donde pusiste el CNAME de
validación de ACM, agrega otro registro **CNAME**:

| Nombre | Valor |
|---|---|
| `caseritoai` | `$env:CLOUDFRONT_DOMAIN` (algo como `d1234abcd5678.cloudfront.net`) |

**En Hostinger (hPanel):** mismo lugar que en 13.1 — hPanel → Dominios →
`hameraidata.com` → Administrar → DNS/Nameservers → Añadir registro →
CNAME. Aquí sí el **Nombre** es simplemente `caseritoai` (sin
`.hameraidata.com`, Hostinger lo agrega solo), y el **Target** es el valor
de `$env:CLOUDFRONT_DOMAIN` (el `.cloudfront.net` completo).

**Prueba:**

```powershell
nslookup caseritoai.hameraidata.com
curl.exe https://caseritoai.hameraidata.com/health
```

Debe resolver hacia tu distribución y responder
`{"status":"ok","version":"1.0.0"}` — igual que en 13.2, pero ahora por tu
propio dominio. La propagación DNS puede tardar desde minutos hasta un par
de horas.

---

### 13.4. Apuntar el frontend al dominio nuevo

Ya está hecho en el repo:

- `frontend/eas.json` → `build.production.env.EXPO_PUBLIC_API_URL` =
  `https://caseritoai.hameraidata.com`.
- `.github/workflows/deploy-frontend-ota.yml` → mismo valor, seteado
  explícitamente como env del paso `eas update` (ese comando no lee
  `eas.json`, así que si cambias la URL de nuevo, actualízala en **ambos**
  lugares).

Esto es un cambio de solo JS (ninguna dependencia nativa, ningún permiso
nuevo) — no requiere bump de `runtimeVersion` ni un `.aab` nuevo. Con
`deploy-frontend-ota.yml` corriendo en el próximo push a `main`, todos los
usuarios que ya tengan el build de Internal testing instalado reciben el
nuevo `EXPO_PUBLIC_API_URL` como actualización OTA (previa autorización en
`BannerActualizacion`, como siempre).

**Prueba final, de punta a punta:**

1. Push a `main` (o `workflow_dispatch` manual de `deploy-frontend-ota.yml`).
2. Confirma en GitHub Actions que `ota-update` termina en verde.
3. Abre la app instalada, acepta la actualización en el banner.
4. Entra a cualquier pantalla que llame a la API (ej. lista de clientes o
   ventas) y confirma que carga datos reales — eso valida que
   `caseritoai.hameraidata.com` sirve tráfico real de la app, no solo
   `curl`.

---

## 14. Tiempo real (WebSocket) — clientes, movimientos y ventas sin refresh manual

Resuelve el pedido de que un fiado, un pago o una venta registrada en un
dispositivo aparezca solo (sin pull-to-refresh) en cualquier otro
dispositivo logueado al mismo negocio. Ya desplegado (2026-07-15) —
piezas:

- `backend/app/websocket_handler.py` — handler de `$connect`/`$disconnect`
  para una **segunda función Lambda** (`caseritoai-ws`), misma imagen de
  Docker que `caseritoai-api`, solo cambia el comando configurado.
- `backend/app/services/realtime_service.py` — lo llama la función Lambda
  **principal** (`caseritoai-api`) cada vez que se crea un cliente,
  proveedor, movimiento o venta; empuja el evento a todos los dispositivos
  conectados de ese negocio.
- Tabla DynamoDB `caseritoai-ws-connections` — conexiones activas
  (`connection_id` → `negocio_id`), compartida por ambas funciones.
- `frontend/src/services/realtime.ts` + `frontend/src/store/realtimeStore.ts`
  — cliente WebSocket que se conecta al loguearse y reconecta solo si se
  cae; las pantallas de clientes ya escuchan sus eventos.

Si algún día se desarma esta infraestructura, la app sigue funcionando
igual (las pantallas ya tienen un refresco propio al volver a tener foco,
ver commit `6517a46`) — `notificar_negocio()` es un no-op en cuanto
`WS_MANAGEMENT_ENDPOINT` quede vacío, no rompe nada.

### 14.1. Tabla DynamoDB de conexiones

**Crear:**

```powershell
aws dynamodb create-table --table-name caseritoai-ws-connections `
  --attribute-definitions AttributeName=connection_id,AttributeType=S AttributeName=negocio_id,AttributeType=S `
  --key-schema AttributeName=connection_id,KeyType=HASH `
  --global-secondary-indexes "IndexName=negocio_id-index,KeySchema=[{AttributeName=negocio_id,KeyType=HASH}],Projection={ProjectionType=ALL}" `
  --billing-mode PAY_PER_REQUEST `
  --tags Key=Project,Value=caseritoai

aws dynamodb wait table-exists --table-name caseritoai-ws-connections
```

`PAY_PER_REQUEST` (on-demand): sin capacidad reservada que pagar en reposo
— coherente con el resto de esta infraestructura (Lambda + Function URL),
que también factura por uso real y no por capacidad encendida.

**Eliminar:**

```powershell
aws dynamodb delete-table --table-name caseritoai-ws-connections
```

---

### 14.2. Segunda función Lambda (`caseritoai-ws`), misma imagen

Usa la MISMA imagen de `caseritoai-api` (la que ya construye
`deploy-caseritoai.yml`) — solo se le indica un comando distinto para que
ejecute `app.websocket_handler.handler` en vez del Mangum/FastAPI normal.
No hace falta un Dockerfile ni un pipeline de build aparte.

**Rol de ejecución** (reutiliza el mismo trust policy del paso 3 — el
principal que asume el rol, `lambda.amazonaws.com`, es idéntico):

```powershell
aws iam create-role --role-name caseritoai-ws-lambda-execution-role --assume-role-policy-document file://infra/aws/caseritoai-lambda-trust-policy.json --tags Key=Project,Value=caseritoai

aws iam attach-role-policy --role-name caseritoai-ws-lambda-execution-role --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

Permiso extra para leer/escribir SOLO la tabla de conexiones (nada más de
tu cuenta):

```powershell
Copy-Item infra/aws/caseritoai-ws-lambda-policy.json.example infra/aws/caseritoai-ws-lambda-policy.json
```

Edita `infra/aws/caseritoai-ws-lambda-policy.json` y reemplaza
`REEMPLAZAR_REGION`/`REEMPLAZAR_CUENTA` con tu región (ej. `us-east-1`) y
tu `Account` (el mismo que ya usas — sale de `aws sts get-caller-identity`).
Este archivo queda en `.gitignore` (tiene tu Account ID).

```powershell
aws iam put-role-policy --role-name caseritoai-ws-lambda-execution-role --policy-name caseritoai-ws-conexiones-policy --policy-document file://infra/aws/caseritoai-ws-lambda-policy.json
```

**Crear la función**, con el comando (`--image-config`) apuntando al
handler de WebSocket en vez del que usa `caseritoai-api` por defecto. El
JSON va en un archivo (`infra/aws/caseritoai-ws-image-config.json`, ya en
el repo, sin datos sensibles) en vez de inline — pasarlo directo como
`'{"Command":["..."]}'` falla en PowerShell con "Invalid JSON" porque las
comillas dobles se pierden al cruzar backticks de línea:

```powershell
aws lambda create-function --function-name caseritoai-ws --package-type Image `
  --code ImageUri="$($env:AWS_ACCOUNT_ID).dkr.ecr.$($env:AWS_REGION).amazonaws.com/caseritoai-api:latest" `
  --role "arn:aws:iam::$($env:AWS_ACCOUNT_ID):role/caseritoai-ws-lambda-execution-role" `
  --image-config file://infra/aws/caseritoai-ws-image-config.json `
  --timeout 10 --memory-size 256 --architectures x86_64 --tags Project=caseritoai

aws lambda wait function-active --function-name caseritoai-ws
```

**[v2] Obligatorio — variables de entorno de `caseritoai-ws`.** El comando
de arriba crea la función SIN variables, así que `SECRET_KEY` quedaba
aleatoria y distinta a la de `caseritoai-api` → todo WebSocket respondía 401.
Desde v2 el backend no arranca sin `SECRET_KEY` y el pipeline verifica que
sea idéntica en ambas funciones. Cópiala sin mostrarla en pantalla:

```powershell
# Ojo: --environment REEMPLAZA todas las variables de caseritoai-ws.
# Revisa primero si ya tiene alguna:
aws lambda get-function-configuration --function-name caseritoai-ws --query "keys(Environment.Variables)"
$sk = aws lambda get-function-configuration --function-name caseritoai-api --query "Environment.Variables.SECRET_KEY" --output text
$rd = aws lambda get-function-configuration --function-name caseritoai-api --query "Environment.Variables.REDIS_URL" --output text
# [v2] REDIS_URL también: con ella el WebSocket rechaza dispositivos con sesión revocada
aws lambda update-function-configuration --function-name caseritoai-ws --environment "Variables={SECRET_KEY=$sk,REDIS_URL=$rd}"
Remove-Variable sk, rd
```

Memoria/timeout más chicos que `caseritoai-api` (10s/256MB en vez de
30s/512MB): este handler solo escribe/borra una fila de DynamoDB, no
interpreta audio ni llama a OpenAI.

**Eliminar** (política, rol, y función — en ese orden):

```powershell
aws iam delete-role-policy --role-name caseritoai-ws-lambda-execution-role --policy-name caseritoai-ws-conexiones-policy
aws iam detach-role-policy --role-name caseritoai-ws-lambda-execution-role --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws iam delete-role --role-name caseritoai-ws-lambda-execution-role
aws lambda delete-function --function-name caseritoai-ws
```

---

### 14.3. API Gateway WebSocket API

```powershell
$wsApi = aws apigatewayv2 create-api --name caseritoai-ws-api --protocol-type WEBSOCKET --route-selection-expression '$request.body.action' --tags Project=caseritoai | ConvertFrom-Json
$env:WS_API_ID = $wsApi.ApiId
echo $env:WS_API_ID
```

**Integración** hacia la función `caseritoai-ws` (una sola integración,
las tres rutas la comparten):

```powershell
$integ = aws apigatewayv2 create-integration --api-id $env:WS_API_ID --integration-type AWS_PROXY --integration-uri "arn:aws:apigateway:$($env:AWS_REGION):lambda:path/2015-03-31/functions/arn:aws:lambda:$($env:AWS_REGION):$($env:AWS_ACCOUNT_ID):function:caseritoai-ws/invocations" --content-handling-strategy CONVERT_TO_TEXT | ConvertFrom-Json
$env:WS_INTEGRATION_ID = $integ.IntegrationId
```

**Rutas** (`$connect`, `$disconnect`, `$default` — los tres nombres son
literales especiales de API Gateway, no placeholders a reemplazar):

```powershell
aws apigatewayv2 create-route --api-id $env:WS_API_ID --route-key '$connect' --target "integrations/$env:WS_INTEGRATION_ID"
aws apigatewayv2 create-route --api-id $env:WS_API_ID --route-key '$disconnect' --target "integrations/$env:WS_INTEGRATION_ID"
aws apigatewayv2 create-route --api-id $env:WS_API_ID --route-key '$default' --target "integrations/$env:WS_INTEGRATION_ID"
```

**Permiso** para que API Gateway invoque la función `caseritoai-ws`:

```powershell
aws lambda add-permission --function-name caseritoai-ws --statement-id caseritoai-ws-apigateway-invoke --action lambda:InvokeFunction --principal apigateway.amazonaws.com --source-arn "arn:aws:execute-api:$($env:AWS_REGION):$($env:AWS_ACCOUNT_ID):$($env:WS_API_ID)/*"
```

**Deploy + stage** (`production`, con auto-deploy — así cambios futuros de
rutas no requieren un `create-deployment` manual):

```powershell
aws apigatewayv2 create-stage --api-id $env:WS_API_ID --stage-name production --auto-deploy

$env:WS_URL = "wss://$($env:WS_API_ID).execute-api.$($env:AWS_REGION).amazonaws.com/production"
$env:WS_MANAGEMENT_ENDPOINT = "https://$($env:WS_API_ID).execute-api.$($env:AWS_REGION).amazonaws.com/production"
echo "WS_URL (frontend): $env:WS_URL"
echo "WS_MANAGEMENT_ENDPOINT (backend): $env:WS_MANAGEMENT_ENDPOINT"
```

Anota ambos valores — el primero (`wss://`) es lo que consume el
frontend; el segundo (`https://`, mismo host, mismo path, protocolo
distinto) es lo que necesita `boto3` en `realtime_service.py` para llamar
`post_to_connection`.

**Eliminar** (basta con borrar la API completa — arrastra rutas,
integraciones y stage con ella):

```powershell
aws lambda remove-permission --function-name caseritoai-ws --statement-id caseritoai-ws-apigateway-invoke
aws apigatewayv2 delete-api --api-id $env:WS_API_ID
```

---

### 14.4. Conectar la función principal (`caseritoai-api`) al WebSocket

El Lambda principal necesita permiso para consultar la tabla de conexiones
y para empujar mensajes (`execute-api:ManageConnections`) — se agrega
sobre el rol que ya existe (`caseritoai-lambda-execution-role`, paso 3),
no uno nuevo:

```powershell
Copy-Item infra/aws/caseritoai-ws-management-policy.json.example infra/aws/caseritoai-ws-management-policy.json
```

Edita `infra/aws/caseritoai-ws-management-policy.json` y reemplaza
`REEMPLAZAR_REGION`, `REEMPLAZAR_CUENTA` y `REEMPLAZAR_API_ID` (este
último es `$env:WS_API_ID` del paso 14.3). Este archivo también queda en
`.gitignore`.

```powershell
aws iam put-role-policy --role-name caseritoai-lambda-execution-role --policy-name caseritoai-ws-management-policy --policy-document file://infra/aws/caseritoai-ws-management-policy.json
```

**Variable de entorno** `WS_MANAGEMENT_ENDPOINT` en `caseritoai-api`
(agrégala a `infra/aws/caseritoai-lambda-env.json` del paso 7, junto a las
demás, y vuelve a correr el comando de ese paso — o directo así, sin
tocar las otras variables):

```powershell
aws lambda update-function-configuration --function-name caseritoai-api --environment "Variables={WS_MANAGEMENT_ENDPOINT=$env:WS_MANAGEMENT_ENDPOINT}"
```

**Ojo:** `update-function-configuration --environment` REEMPLAZA todo el
bloque de variables de entorno, no lo mezcla — si usas el comando de
arriba tal cual, borrarías `DATABASE_URL`, `REDIS_URL`, etc. Lo seguro es
editar `infra/aws/caseritoai-lambda-env.json` (agregar
`"WS_MANAGEMENT_ENDPOINT": "..."` a las variables que ya tiene) y volver a
correr el comando del paso 7 completo.

**Eliminar** (quitar la policy del rol compartido; la variable de entorno
no necesita "eliminarse" aparte, se limpia junto con el resto de
variables si algún día desarmas la función completa en el paso 4):

```powershell
aws iam delete-role-policy --role-name caseritoai-lambda-execution-role --policy-name caseritoai-ws-management-policy
```

---

### 14.5. CI/CD: que cada deploy también actualice `caseritoai-ws`

Ya hecho en el repo — `.github/workflows/deploy-caseritoai.yml` tiene
estos dos steps al final del job, sin `continue-on-error` (la función
`caseritoai-ws` ya existe, así que un fallo real acá sí tumba el
workflow):

```yaml
      - name: Actualizar código de la función Lambda de WebSocket
        run: |
          aws lambda update-function-code \
            --function-name caseritoai-ws \
            --image-uri "${{ steps.build.outputs.image_uri }}" \
            --publish

      - name: Esperar a que el update de WebSocket termine
        run: |
          aws lambda wait function-updated \
            --function-name caseritoai-ws
```

La política de IAM del usuario de CI/CD (`backend/iam-policy-github-actions.json`)
ya incluía permisos sobre `caseritoai-ws` desde que se creó — no hizo
falta tocarla.

### 14.6. Apuntar el frontend al WebSocket

Ya hecho en el repo:

- `frontend/eas.json` → `build.preview.env` y `build.production.env` →
  `EXPO_PUBLIC_WS_URL` con el valor real (por si algún día se corre `eas
  build` manual para un APK de prueba).
- `.github/workflows/deploy-frontend-build.yml` → mismo valor, leído de
  una GitHub Actions **Variable** (no Secret, no es sensible) en el paso
  "Compilar y firmar el .aab con Gradle" — este workflow no lee
  `eas.json`, arma el `.aab` directo con Gradle.
- `.github/workflows/deploy-frontend-ota.yml` → ya estaba preparado para
  leer la misma Variable (`${{ vars.EXPO_PUBLIC_WS_URL }}`).

Falta un solo paso manual (no hay API para esto): **GitHub → Settings →
Secrets and variables → Actions → pestaña "Variables" → New repository
variable** → `EXPO_PUBLIC_WS_URL` = tu `$env:WS_URL` (`wss://...` del
paso 14.3).

**Prueba de punta a punta:**

1. Genera un build nuevo (`eas build` con el `EXPO_PUBLIC_WS_URL` ya
   puesto en `eas.json`) o publica un OTA (con la variable de GitHub ya
   configurada).
2. Loguéate en dos dispositivos (o un dispositivo + Postman/`wscat` contra
   `$env:WS_URL?token=TU_JWT`) con el mismo negocio.
3. Registra un fiado por voz en uno de los dos.
4. El otro debe actualizar su lista de clientes o el saldo del cliente
   afectado sin que el usuario haga pull-to-refresh.

---

## 15. Build de Android sin EAS Build (GitHub Actions) + auto-submit a Play Store

### 15.1. Por qué

El plan gratis de EAS Build (el servicio de compilación nativa de Expo) solo
incluye una cantidad limitada de builds de Android por mes, y se agota
rápido en la fase de pruebas de una app nueva (varios intentos por cada
bug de compilación). El plan de pago más barato (Starter) cuesta $19/mes
solo para desbloquear más builds — para este proyecto, en vez de pagar,
se movió el build nativo completo (Gradle + Android SDK) al runner de
GitHub Actions, que es gratis dentro de los minutos incluidos del plan de
GitHub (2,000 min/mes en repos privados — un build tarda ~15-20 min, así
que alcanza para 100+ builds/mes). **EAS Update (OTA) no se toca** — sigue
siendo el mecanismo para cambios de solo JS (ver sección 13.4), es un
servicio aparte con su propio tier gratis, no consume la cuota de EAS
Build.

`.github/workflows/deploy-frontend-build.yml` es el workflow afectado —
antes corría `eas build --auto-submit`, ahora instala el Android SDK
directo en el runner y corre `./gradlew bundleRelease`.

### 15.2. Firma del `.aab` (keystore) — migración desde EAS, un solo uso

El keystore de firma de producción ya existía en los servidores de Expo
(se generó ahí la primera vez que se corrió `eas build`). Para poder
firmar localmente en GitHub Actions sin depender de EAS, se extrajo una
sola vez:

```powershell
cd frontend
eas credentials
# Android → production → "Keystore: Manage everything needed to build your project"
#   → "Download existing keystore" → "yes" (para ver las contraseñas)
# Guarda un archivo tipo @tu-cuenta__caseritoai.jks en la carpeta actual,
# e imprime en la terminal: Keystore password, Key alias, Key password.
```

Convertir el archivo a base64 y copiarlo al portapapeles:

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("ruta\al\archivo.jks")) | Set-Clipboard
```

**Secrets de GitHub** (Settings → Secrets and variables → Actions → New
repository secret):

| Secret | Valor |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | el base64 de arriba |
| `ANDROID_KEYSTORE_PASSWORD` | "Keystore password" que mostró `eas credentials` |
| `ANDROID_KEY_ALIAS` | "Key alias" que mostró `eas credentials` |
| `ANDROID_KEY_PASSWORD` | "Key password" que mostró `eas credentials` |

**Nunca se commitea el `.jks`** — `.gitignore` ya bloquea `*.jks` y
`*.keystore` en todo el repo. Borra el archivo local después de cargar el
secret (`Remove-Item ruta\al\archivo.jks`).

Este paso **es de una sola vez** — el keystore no cambia entre builds, así
que no hace falta repetirlo salvo que decidas rotar la clave (Play
Console → Configuración → Integridad de la app → firma de apps → resetear
clave de carga).

### 15.3. `versionCode` / `versionName` — ya no los maneja EAS

Antes, `eas.json` (`build.production.autoIncrement: true`) delegaba el
conteo de `versionCode` al servidor de EAS. Sin EAS Build, ese contador ya
no aplica — `frontend/android/app/build.gradle` ahora calcula
`versionCode`/`versionName` a partir de propiedades de Gradle
(`-PVERSION_CODE=N -PVERSION_NAME=X.Y.Z`), con valores por defecto (`1` /
`1.0.0`) para builds locales de desarrollo donde no se pasan.

El workflow calcula `VERSION_CODE = 100 + numero_de_corrida_del_workflow`
(la base 100 es para quedar por encima del último valor que alcanzó el
contador de EAS, que llegó a 11) y `VERSION_NAME` lo lee de
`frontend/app.json` (`expo.version`).

### 15.4. Service account de Google Cloud (para que el `.aab` se suba solo a Play Store)

Sin esto, el workflow igual compila el `.aab` pero lo deja como artefacto
descargable — hay que bajarlo y subirlo a mano en Play Console cada vez.
Con esto configurado, el workflow lo sube solo al track "Internal
testing".

**Costo: $0 siempre.** La Android Publisher API (la que usa este service
account) no cobra por uso, sin importar cuántas veces se llame — Google
solo exige que el proyecto de Google Cloud tenga una cuenta de
facturación vinculada como verificación de identidad, pero no cobra nada
mientras no actives otros servicios de pago en ese mismo proyecto.

**Crear:**

```powershell
gcloud auth login

# El ID debe ser único en todo Google Cloud
$env:GCP_PROJECT_ID = "caseritoai-play-$(Get-Random -Maximum 99999)"
gcloud projects create $env:GCP_PROJECT_ID --name="CaseritoAI Play Publisher"
gcloud config set project $env:GCP_PROJECT_ID

gcloud services enable androidpublisher.googleapis.com --project=$env:GCP_PROJECT_ID

gcloud iam service-accounts create caseritoai-play-publisher --project=$env:GCP_PROJECT_ID --display-name="CaseritoAI Play Publisher"

# Esto descarga google-service-account.json en la carpeta actual
gcloud iam service-accounts keys create google-service-account.json --iam-account="caseritoai-play-publisher@$($env:GCP_PROJECT_ID).iam.gserviceaccount.com"
```

**Eliminar:**

```powershell
gcloud iam service-accounts delete "caseritoai-play-publisher@$($env:GCP_PROJECT_ID).iam.gserviceaccount.com" --project=$env:GCP_PROJECT_ID
gcloud projects delete $env:GCP_PROJECT_ID
```

### 15.5. Vincular el service account en Play Console (solo se puede a mano — Google no expone API para esto)

Google eliminó la página dedicada "Acceso a la API" de Play Console — el
flujo actual trata al service account como si fuera un usuario más:

1. Play Console → **Usuarios y permisos** → **Gestionar usuarios** →
   invitar nuevo usuario, con el correo exacto del service account
   (`caseritoai-play-publisher@TU_PROJECT_ID.iam.gserviceaccount.com`).
2. En la lista de usuarios ya aparece activo (a diferencia de un humano,
   no necesita "aceptar" la invitación) → clic en **Gestionar** en su fila.
3. Pestaña **"Permisos de la cuenta"** → sección **"Versiones"** → marcar
   ÚNICAMENTE **"Lanzar aplicaciones en canales de pruebas"**. Dejar
   desmarcado "Administrador (todos los permisos)" y "Lanzar a
   producción..." — este service account solo debe poder subir a
   pruebas internas, nunca a producción directamente ni administrar la
   cuenta (principio de mínimo privilegio: si el pipeline de CI se
   compromete algún día, el daño queda contenido).
4. Guardar cambios.

### 15.6. Cargar el service account como secret de GitHub

```powershell
cd frontend
Get-Content -Raw google-service-account.json | gh secret set GOOGLE_SERVICE_ACCOUNT_KEY
Remove-Item google-service-account.json
```

(Si no tienes `gh` CLI, la alternativa manual es abrir el archivo con
`notepad`, copiar todo su contenido, y pegarlo como valor del secret
`GOOGLE_SERVICE_ACCOUNT_KEY` desde Settings → Secrets and variables →
Actions en GitHub.)

### 15.7. Resumen de secrets de GitHub para el build de Android

| Secret | De dónde sale |
|---|---|
| `EXPO_TOKEN` | `eas login` local, luego generar un token en expo.dev (para `deploy-frontend-ota.yml`, que sí sigue usando EAS Update) |
| `ANDROID_KEYSTORE_BASE64` | sección 15.2 |
| `ANDROID_KEYSTORE_PASSWORD` | sección 15.2 |
| `ANDROID_KEY_ALIAS` | sección 15.2 |
| `ANDROID_KEY_PASSWORD` | sección 15.2 |
| `GOOGLE_SERVICE_ACCOUNT_KEY` | sección 15.4/15.6 |

### 15.8. Verificación

1. GitHub → Actions → workflow **"CaseritoAI Frontend — build nativo y
   submit a Play Store"** → **Run workflow** (o push a `main` tocando
   `frontend/android/**`).
2. En el job `build-and-submit`, confirmar que el step **"Subir a
   Internal testing en Google Play"** corre (no aparece omitido/gris) —
   si el step **"Verificar si ya está configurada la credencial de
   Play"** imprime que el secret no está configurado, revisa el paso
   15.6.
3. Play Console → CaseritoAi → Prueba interna → debe aparecer la versión
   nueva sin que la hayas subido a mano.

---

## Orden recomendado para levantar todo de cero

1 → 2 → 3 → 4 → 5 → 7 → 8 → 9, luego push a `main`. La sección 13 (dominio
propio) y la 14 (tiempo real / WebSocket) son independientes y opcionales
— hazlas cuando quieras, una vez que la Function URL cruda ya responda
bien. Dentro de la 14, el orden interno es 14.1 → 14.2 → 14.3 → 14.4 →
14.5 → 14.6. La sección 15 (build de Android sin EAS) también es
independiente — hazla cuando quieras dejar de depender de la cuota de EAS
Build.

## Orden recomendado para eliminar todo (inverso)

Elimina en este orden — cada comando ya está arriba, en su sección
correspondiente:

15 (si la armaste: borra el service account/proyecto de Google Cloud —
sección 15.4 — y los secrets de GitHub a mano, no hay CLI para eso) → 14
(si la armaste: 14.3 → 14.4 → 14.2 → 14.1 — revierte primero lo que
depende de lo demás) → 13 (si la armaste: borra el registro CNAME de tu
DNS a mano, luego `13.2` → `13.1`) → 9 (borra los secrets manualmente
desde GitHub, no hay CLI) → 8 → 5 → 6 → 4 → 3 → 1

Neon y Upstash se cancelan aparte, desde sus propios paneles — no son
recursos de AWS.
