# README 3 — Eliminar **solo y exclusivamente** los servicios de CaseritoAI

> ⚠️ **Es irreversible.** Lee el documento completo antes de ejecutar el primer comando.
> Todos los comandos son PowerShell, desde la raíz del repo, con un perfil de AWS **administrador**: el usuario operador, a propósito, no puede borrar recursos.

## [APRENDE] Cómo se evita borrar algo ajeno

1. **Se identifica cada recurso por su nombre o alias exacto** (`caseritoai-api`, `caseritoai.hameraidata.com`…), nunca por "lo que parece".
2. **Primero se hace un inventario** (`caseritoai_infra.py inventario`), y lo que no aparece ahí no se toca.
3. **Se borra en orden inverso a las dependencias.** Por ejemplo, un certificado en uso por CloudFront no se puede borrar hasta borrar la distribución.
4. **Se confirma antes de cada bloque** con `Select-Object` (qué se va a borrar) y después de cada bloque (que ya no existe).

### 🚫 NO TOCAR: no es de CaseritoAI

| Recurso | Por qué |
|---|---|
| CloudFront **`d2hdlsfc51bo2o.cloudfront.net`** (alias `hameraidata.com` / `www`) | Es la **landing** de hameraidata.com. `inventario` la marca como "CloudFront AJENA" |
| DNS de Hostinger: registros `@`, `www`, `MX`, `TXT` del dominio y cualquiera que **no** se llame `caseritoai` ni `_xxxx.caseritoai` | Son del dominio y de la landing |
| GitHub Pages `hameaidata.github.io` | Es la landing |
| La cuenta de AWS, el usuario raíz y otros usuarios o roles que no empiecen con `caseritoai-` | Son de la cuenta y de otros proyectos |
| El dominio `hameraidata.com` en Hostinger | Solo se borran **registros** de CaseritoAI, nunca el dominio |

---

## Paso 0 — Preparación (no borra nada)

```powershell
$env:AWS_PROFILE = "default"       # perfil ADMINISTRADOR
$env:AWS_REGION  = "us-east-1"
aws sts get-caller-identity        # confirma que estás en la cuenta correcta
.\backend\.venv\Scripts\Activate.ps1
python infra\scripts\caseritoai_infra.py inventario | Tee-Object -FilePath inventario-antes-de-borrar.txt
```

Guarda `inventario-antes-de-borrar.txt`. Si aparece alguna línea **"Etiquetado sin identificar"**, revísala a mano antes de continuar.

### 0.1 Respaldo de la base de datos (muy recomendado)

[APRENDE] `pg_dump` (viene con el cliente de PostgreSQL: postgresql.org/download, opción "Command Line Tools") exporta toda la base a un archivo. Con él podrías recrear CaseritoAI en el futuro. Usa la connection string **directa** de Neon (sin `-pooler`) y el formato `postgresql://...?sslmode=require`:

```powershell
pg_dump "postgresql://USUARIO:PASSWORD@ep-xxx.us-east-1.aws.neon.tech/caseritoai?sslmode=require" -Fc -f caseritoai-backup.dump
```

Guarda también, **fuera del repo**:
- la keystore de Android (`.jks`) y sus contraseñas, porque sin ellas nunca más podrías actualizar la app en Play;
- `infra/aws/caseritoai-lambda-env.json`.

---

## Paso 1 — Cortar las entradas (para que nada vuelva a crear recursos)

[APRENDE] Si borras las Lambdas pero el workflow sigue activo, el siguiente `push` intentaría desplegar otra vez. Primero se apagan los disparadores:

```powershell
foreach ($wf in "deploy-caseritoai.yml","cron-suscripciones.yml","deploy-frontend-build.yml","frontend-ci.yml") {
  gh workflow disable $wf -R hameaidata/caseritoai
}
gh workflow list -R hameaidata/caseritoai --all    # todos deben quedar "disabled_manually"
```

---

## Paso 2 — DNS en Hostinger (manual)

hPanel → Dominios → `hameraidata.com` → **DNS / Nameservers**. Borra **solo** estos registros:

| Tipo | Nombre | Qué era |
|---|---|---|
| CNAME | `caseritoai` | Apuntaba a la distribución de CloudFront de la API |
| CNAME | `_a79865eb4cd1a6ab990a45779b4e0b96.caseritoai` (o el `_xxxx.caseritoai` que veas) | Validación del certificado ACM |
| A | `api` → `18.204.164.70` y A `backend` → `54.174.82.130` | Restos de un despliegue antiguo. **Bórralos solo si confirmas que eran de CaseritoAI** |

Comprueba con `nslookup caseritoai.hameraidata.com`, que debe responder "Non-existent domain" (puede tardar según el TTL).

---

## Paso 3 — CloudFront de la API (≈ 15–20 min)

[APRENDE] CloudFront no deja borrar una distribución habilitada: primero se deshabilita, se espera a que el cambio se propague por toda su red global y recién entonces se borra.

```powershell
$dists = (aws cloudfront list-distributions | ConvertFrom-Json).DistributionList.Items
$cf = $dists | Where-Object { $_.Aliases.Items -contains "caseritoai.hameraidata.com" }
$cf | Select-Object Id, DomainName, @{n="Alias";e={$_.Aliases.Items -join ","}}   # CONFIRMA: alias caseritoai, NO d2hdlsfc51bo2o
```

Solo si la salida es la distribución de CaseritoAI:

```powershell
$cfg = aws cloudfront get-distribution-config --id $cf.Id | ConvertFrom-Json
$cfg.DistributionConfig.Enabled = $false
[IO.File]::WriteAllText("$env:TEMP\cf-disable.json", ($cfg.DistributionConfig | ConvertTo-Json -Depth 30))   # UTF-8 sin BOM
aws cloudfront update-distribution --id $cf.Id --distribution-config "file://$env:TEMP\cf-disable.json" --if-match $cfg.ETag
aws cloudfront wait distribution-deployed --id $cf.Id
$etag = (aws cloudfront get-distribution --id $cf.Id | ConvertFrom-Json).ETag
aws cloudfront delete-distribution --id $cf.Id --if-match $etag
```

## Paso 4 — Certificado ACM

```powershell
$cert = aws acm list-certificates --region us-east-1 --query "CertificateSummaryList[?DomainName=='caseritoai.hameraidata.com'].CertificateArn" --output text
$cert                                   # CONFIRMA que es un solo ARN
aws acm delete-certificate --certificate-arn $cert --region us-east-1
```

> Si responde `ResourceInUseException`, la distribución del Paso 3 todavía no terminó de borrarse. Espera unos minutos.

## Paso 5 — Tiempo real: API Gateway WebSocket y DynamoDB

```powershell
$wsApi = aws apigatewayv2 get-apis --query "Items[?Name=='caseritoai-ws-api'].ApiId" --output text
$wsApi                                  # CONFIRMA: un solo ID
aws apigatewayv2 delete-api --api-id $wsApi        # [APRENDE] borra también rutas, integración y stage
aws dynamodb delete-table --table-name caseritoai-ws-connections
```

## Paso 6 — Lambdas

[APRENDE] Borrar la función borra con ella su Function URL, sus permisos públicos y sus versiones publicadas.

```powershell
aws lambda delete-function --function-name caseritoai-ws
aws lambda delete-function --function-name caseritoai-api
```

## Paso 7 — Roles de IAM de las Lambdas

[APRENDE] Un rol no se puede borrar mientras tenga políticas: primero se borran las inline (las que viven dentro del rol) y se desasocian las administradas (las de AWS, que no se borran, solo se desconectan).

```powershell
foreach ($rol in "caseritoai-lambda-execution-role","caseritoai-ws-lambda-execution-role") {
  (aws iam list-role-policies --role-name $rol --query PolicyNames --output json | ConvertFrom-Json) |
    ForEach-Object { aws iam delete-role-policy --role-name $rol --policy-name $_ }
  (aws iam list-attached-role-policies --role-name $rol --query "AttachedPolicies[].PolicyArn" --output json | ConvertFrom-Json) |
    ForEach-Object { aws iam detach-role-policy --role-name $rol --policy-arn $_ }
  aws iam delete-role --role-name $rol
}
```

## Paso 8 — Usuarios de IAM (CI y operador)

```powershell
foreach ($u in "caseritoai-ci-deploy","caseritoai-operador") {
  (aws iam list-access-keys --user-name $u --query "AccessKeyMetadata[].AccessKeyId" --output json | ConvertFrom-Json) |
    ForEach-Object { aws iam delete-access-key --user-name $u --access-key-id $_ }
  (aws iam list-user-policies --user-name $u --query PolicyNames --output json | ConvertFrom-Json) |
    ForEach-Object { aws iam delete-user-policy --user-name $u --policy-name $_ }
  aws iam delete-user --user-name $u
}
aws configure list-profiles      # luego borra a mano el bloque [caseritoai] de %USERPROFILE%\.aws\credentials y [profile caseritoai] de %USERPROFILE%\.aws\config
```

> Si `caseritoai-operador` no existe porque nunca lo creaste, ese comando solo da `NoSuchEntity`. Es inofensivo.

## Paso 9 — ECR, logs y S3

```powershell
aws ecr delete-repository --repository-name caseritoai-api --force    # --force: borra también todas las imágenes
aws logs delete-log-group --log-group-name /aws/lambda/caseritoai-api
aws logs delete-log-group --log-group-name /aws/lambda/caseritoai-ws
# Solo si el inventario mostró "S3 caseritoai-reports existe":
aws s3 rb s3://caseritoai-reports --force
```

## Paso 10 — Comprobar que AWS quedó limpio

```powershell
python infra\scripts\caseritoai_infra.py inventario
```

Todas las líneas deben decir **"no existe"**, salvo "CloudFront AJENA" (la landing, que sigue intacta). Para confirmar que ya no hay costo, al día siguiente revisa AWS Console → **Billing → Cost Explorer**, filtrando por la etiqueta `Project = caseritoai`.

---

## Paso 11 — Servicios fuera de AWS (manual, en cada panel)

| Servicio | Acción | Dónde |
|---|---|---|
| **Neon** | Borrar el proyecto de CaseritoAI (después del respaldo del Paso 0.1). Si el proyecto tuviera otras bases, borra solo la base `caseritoai` | console.neon.tech → proyecto → Settings → Delete project |
| **Upstash** | Borrar la base Redis de CaseritoAI | console.upstash.com → base → Settings → Delete |
| **OpenAI** | Revocar la clave de CaseritoAI (y las que estén cargadas en el panel de admin) | platform.openai.com → API keys → Revoke |
| **Culqi** | Regenerar o desactivar las claves. Cerrar el comercio solo si era exclusivo de CaseritoAI | Panel Culqi → Desarrollo → API Keys |
| **Correo** | Revocar la contraseña de aplicación de Gmail (o la clave de Resend) | myaccount.google.com → Seguridad → Contraseñas de aplicaciones |
| **Google Play** | **Despublicar** la app (Google no permite borrar una app que ya fue publicada) | Play Console → CaseritoAI → Publicación → Disponibilidad → Despublicar |
| **Google Cloud** | Borrar el service account usado para subir a Play (README_DEPLOY §15.4) | console.cloud.google.com → IAM → Service accounts |
| **GitHub** | Borrar los secrets y las variables de Actions. Archivar o borrar el repo es otra decisión | `gh secret list -R hameaidata/caseritoai` y luego `gh secret delete NOMBRE -R hameaidata/caseritoai` por cada uno |
| **Expo** | Borrar el proyecto `caseritoai` (opcional) | expo.dev → proyecto → Settings |

---

## Resumen del orden y por qué

```
0 Inventario + respaldo ─▶ 1 Apagar workflows ─▶ 2 DNS ─▶ 3 CloudFront ─▶ 4 ACM
─▶ 5 API Gateway + DynamoDB ─▶ 6 Lambdas ─▶ 7 Roles ─▶ 8 Usuarios ─▶ 9 ECR/Logs/S3
─▶ 10 Verificar ─▶ 11 Servicios externos
```

- El DNS va antes que CloudFront, para que nadie reciba errores de un dominio que apunta a algo en proceso de borrarse.
- ACM va después de CloudFront, porque el certificado está en uso por la distribución.
- Los roles van después de las Lambdas, porque una Lambda no puede quedarse sin su rol de ejecución.
- Neon va al final, porque guarda los datos de los clientes: es lo único que no se puede reconstruir.
