# Despliegue a producción — CaseritoAI

Guía completa para desplegar el backend de CaseritoAI en AWS bajo un modelo
**pago por uso** (nada corre, nada se cobra, hasta que llega tráfico real),
con CI/CD automático desde GitHub cuando se hace push a `main`.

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
                                       │  externo, pago     │
                                       │  por comando        │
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
- **Neon y Upstash quedan fuera de AWS**, tal como se definió: la base de
  datos (Postgres) y el caché (Redis) son servicios externos, separados del
  cómputo. Esto es intencional — RDS/ElastiCache de AWS no tienen un tier
  gratis permanente, mientras que Neon y Upstash sí.
- **Function URL en vez de API Gateway**: da HTTPS automático sin costo
  extra ni configuración de certificados — no hace falta Caddy/Let's Encrypt
  como en un despliegue en EC2.

---

## 0. Prerrequisitos

- Cuenta de AWS con permisos de administrador (para el setup inicial único).
- Cuenta en [neon.tech](https://neon.tech) con un proyecto creado — copiar
  la **connection string "pooled"** (la que trae `-pooler` en el host; es la
  que soporta bien las conexiones concurrentes de múltiples contenedores
  Lambda, ver nota en la sección 5).
- Cuenta en [upstash.com](https://upstash.com) con una base Redis creada —
  copiar el connection string TLS (`rediss://...`).
- AWS CLI v2 instalado y configurado localmente (`aws configure`) solo para
  este setup inicial — el día a día lo hace GitHub Actions, no tu máquina.
- Docker instalado localmente (para el primer build manual, antes de que
  exista la imagen en ECR con la que crear la función Lambda).

Exporta estas variables en tu terminal para no repetirlas en cada comando:

```bash
export AWS_REGION=us-east-1              # o sa-east-1 (São Paulo, más cerca de Perú)
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
```

---

## 1. Crear el repositorio de imágenes (ECR)

```bash
aws ecr create-repository \
  --repository-name caseritoai-api \
  --image-scanning-configuration scanOnPush=true \
  --region "$AWS_REGION" \
  --tags Key=Project,Value=caseritoai
```

---

## 2. Build y push de la primera imagen (manual, una sola vez)

Lambda exige que la función ya tenga una imagen válida en ECR antes de poder
crearla — este primer build lo haces tú, los siguientes los hace CI/CD.

```bash
cd backend

aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com"

docker build -f Dockerfile.lambda \
  -t "$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/caseritoai-api:init" .

docker push "$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/caseritoai-api:init"

cd ..
```

---

## 3. Rol de ejecución de Lambda

Este es el rol que la propia función asume en tiempo de ejecución — solo
necesita permiso para escribir logs a CloudWatch, nada más (tu API no llama
a ningún otro servicio de AWS).

```bash
aws iam create-role \
  --role-name caseritoai-lambda-execution-role \
  --assume-role-policy-document file://infra/aws/caseritoai-lambda-trust-policy.json \
  --tags Key=Project,Value=caseritoai

aws iam attach-role-policy \
  --role-name caseritoai-lambda-execution-role \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

---

## 4. Crear la función Lambda + Function URL

```bash
aws lambda create-function \
  --function-name caseritoai-api \
  --package-type Image \
  --code ImageUri="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/caseritoai-api:init" \
  --role "arn:aws:iam::$AWS_ACCOUNT_ID:role/caseritoai-lambda-execution-role" \
  --timeout 30 \
  --memory-size 512 \
  --architectures x86_64 \
  --tags Project=caseritoai

aws lambda wait function-active --function-name caseritoai-api

# HTTPS público, sin API Gateway ni certificados que gestionar
aws lambda create-function-url-config \
  --function-name caseritoai-api \
  --auth-type NONE \
  --cors '{"AllowOrigins":["*"],"AllowMethods":["*"],"AllowHeaders":["*"]}'

# Permiso explícito para que el Function URL pueda invocar la función
aws lambda add-permission \
  --function-name caseritoai-api \
  --statement-id caseritoai-public-url \
  --action lambda:InvokeFunctionUrl \
  --principal "*" \
  --function-url-auth-type NONE

# Guarda esta URL — es tu API_URL para el frontend y para el cron de GitHub Actions
aws lambda get-function-url-config --function-name caseritoai-api --query 'FunctionUrl' --output text
```

---

## 5. Variables de entorno de la función

```bash
aws lambda update-function-configuration \
  --function-name caseritoai-api \
  --environment "Variables={
    DEBUG=false,
    DATABASE_URL='postgresql+asyncpg://usuario:password@ep-xxx-pooler.us-east-1.aws.neon.tech/caseritoai?ssl=require',
    REDIS_URL='rediss://default:password@usa1-xxx.upstash.io:6379',
    SECRET_KEY='GENERA_UNO_CON_secrets.token_urlsafe',
    ENABLE_INTERNAL_SCHEDULER=false,
    CRON_SECRET='GENERA_UNO_CON_secrets.token_urlsafe',
    OPENAI_API_KEY='sk-...',
    CULQI_PUBLIC_KEY='pk_live_...',
    CULQI_SECRET_KEY='sk_live_...',
    RESEND_API_KEY='re_...'
  }"
```

Nota importante sobre `DATABASE_URL`: usa el connection string **pooled** de
Neon (el que tiene `-pooler` en el hostname), no el directo. Cada contenedor
Lambda abre su propia conexión sin mantenerla en un pool local (ver el cambio
en `backend/app/db/base.py` — detecta el runtime de Lambda vía la variable
`AWS_LAMBDA_FUNCTION_NAME` que AWS inyecta sola, y usa `NullPool`). Si varios
contenedores Lambda arrancan a la vez bajo tráfico alto, es el pooler de Neon
(PgBouncer del lado del servidor) el que absorbe esa concurrencia — con el
connection string directo te quedarías sin conexiones disponibles rápido.

Genera `SECRET_KEY` y `CRON_SECRET` así:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

---

## 6. Usuario de CI/CD para GitHub Actions

Usuario dedicado, con permisos **únicamente** sobre el repositorio ECR y la
función Lambda de CaseritoAI — no puede tocar ningún otro recurso de tu
cuenta de AWS.

```bash
aws iam create-user --user-name caseritoai-ci-deploy --tags Key=Project,Value=caseritoai

aws iam put-user-policy \
  --user-name caseritoai-ci-deploy \
  --policy-name caseritoai-ci-deploy-policy \
  --policy-document file://infra/aws/caseritoai-ci-policy.json

aws iam create-access-key --user-name caseritoai-ci-deploy
```

El último comando imprime `AccessKeyId` y `SecretAccessKey` — cópialos ahora,
Amazon no los vuelve a mostrar después.

---

## 7. Secrets en GitHub

En el repo: **Settings → Secrets and variables → Actions → New repository secret**

| Secret | Valor |
|---|---|
| `AWS_ACCESS_KEY_ID` | del paso 6 |
| `AWS_SECRET_ACCESS_KEY` | del paso 6 |
| `AWS_REGION` | ej. `us-east-1` |
| `DATABASE_URL` | connection string pooled de Neon |
| `CULQI_PUBLIC_KEY` | clave pública de Culqi |
| `CULQI_SECRET_KEY` | clave secreta de Culqi |
| `API_URL` | el Function URL del paso 4 (para `cron-suscripciones.yml`) |
| `CRON_SECRET` | el mismo valor puesto en el paso 5 |

Con esto, cualquier push a `main` que toque `backend/**` dispara
`.github/workflows/deploy-caseritoai.yml`: build de la imagen, push a ECR,
`alembic upgrade head` contra Neon, seed de configuración, y actualización de
la función Lambda — en ese orden, sin intervención manual.

**Solo `main` despliega.** Cualquier otra rama o pull request no toca
producción — el trigger del workflow está limitado explícitamente a
`branches: [main]`.

---

## 7.1. El cron diario de vencimientos

Ya existe `.github/workflows/cron-suscripciones.yml` (creado junto con el
endpoint `/api/v1/cron/revisar-suscripciones`). Solo falta apuntar su secret
`API_URL` al Function URL de esta Lambda — ya cubierto en la tabla de arriba.
No requiere ningún cambio adicional.

---

## 8. Verificación

```bash
FUNCTION_URL=$(aws lambda get-function-url-config --function-name caseritoai-api --query 'FunctionUrl' --output text)

curl -s "${FUNCTION_URL}health"
# Esperado: {"status":"ok","version":"1.0.0"}

curl -s -X POST "${FUNCTION_URL}api/v1/cron/revisar-suscripciones" \
  -H "X-Cron-Secret: TU_CRON_SECRET"
# Esperado: {"status":"ok"}
```

Actualiza `FRONTEND_URL` / la constante de API del frontend (Expo) para que
apunte a este Function URL como base de la API en producción.

---

## 9. Rollback

Cada imagen queda en ECR taggeada con el SHA del commit
(`caseritoai-api:<sha>`). Para volver a una versión anterior sin esperar un
nuevo build:

```bash
aws lambda update-function-code \
  --function-name caseritoai-api \
  --image-uri "$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/caseritoai-api:<sha_anterior>" \
  --publish
```

---

## 10. Costos esperados

| Componente | Modelo | Costo en reposo | Costo con tráfico |
|---|---|---|---|
| Lambda + Function URL | por invocación + GB-segundo | $0 | Pocos dólares/mes a volumen de piloto (primeras 1M invocaciones/mes son gratis, siempre) |
| Neon | por CU-hora de cómputo activo | $0 (autosuspende a los 5 min) | Incluido en 100 CU-horas/mes gratis a este volumen |
| Upstash | por comando ejecutado | $0 | Incluido en 500,000 comandos/mes gratis |
| ECR | por GB almacenado | Centavos/mes por la imagen guardada | Igual |
| GitHub Actions | por minuto de CI | Gratis (2,000 min/mes en repos privados) | Igual |

El único costo real y constante, sin importar tráfico, es el de OpenAI (pago
por uso de Whisper/GPT), que es independiente de esta infraestructura.

---

## 11. Eliminar el servicio (teardown)

**Todos los comandos de esta sección apuntan por nombre exacto solo a
recursos de CaseritoAI — nunca usan wildcards ni afectan otra cosa en tu
cuenta de AWS.** Ejecútalos en este orden si alguna vez necesitas dar de baja
el servicio por completo.

```bash
# 1. Quitar el permiso público de invocación
aws lambda remove-permission \
  --function-name caseritoai-api \
  --statement-id caseritoai-public-url

# 2. Eliminar el Function URL
aws lambda delete-function-url-config \
  --function-name caseritoai-api

# 3. Eliminar la función Lambda (esto también borra su log group asociado
#    /aws/lambda/caseritoai-api si lo eliminas en el paso 6)
aws lambda delete-function \
  --function-name caseritoai-api

# 4. Eliminar el repositorio ECR y las imágenes que contiene
aws ecr delete-repository \
  --repository-name caseritoai-api \
  --force

# 5. Desasociar y eliminar el rol de ejecución
aws iam detach-role-policy \
  --role-name caseritoai-lambda-execution-role \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole

aws iam delete-role \
  --role-name caseritoai-lambda-execution-role

# 6. Eliminar el log group de CloudWatch (si no se borró solo con la función)
aws logs delete-log-group \
  --log-group-name /aws/lambda/caseritoai-api

# 7. Eliminar el usuario de CI/CD (primero su access key y su policy inline)
aws iam list-access-keys --user-name caseritoai-ci-deploy --query 'AccessKeyMetadata[].AccessKeyId' --output text | \
  xargs -n1 -I{} aws iam delete-access-key --user-name caseritoai-ci-deploy --access-key-id {}

aws iam delete-user-policy \
  --user-name caseritoai-ci-deploy \
  --policy-name caseritoai-ci-deploy-policy

aws iam delete-user \
  --user-name caseritoai-ci-deploy
```

Neon y Upstash se cancelan aparte, desde sus propios paneles — no son
recursos de AWS y no hay nada que borrar aquí para ellos.

**Nunca uses en producción** comandos como `aws lambda list-functions` seguido
de un delete masivo, ni políticas IAM con `Resource: "*"` para acciones
destructivas — toda la automatización de este proyecto (workflow de GitHub
Actions incluido) referencia el nombre `caseritoai-api` de forma explícita,
nunca un patrón que pueda alcanzar otra función o servicio tuyo en la misma
cuenta.
