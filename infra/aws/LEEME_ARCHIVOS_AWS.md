# [APRENDE] Qué es cada archivo de `infra/aws/`

JSON no admite comentarios, así que la explicación de cada archivo va aquí.

**Conceptos base:**
- **Política IAM.** Un JSON que dice *quién puede hacer qué sobre qué*. Cada `Statement` tiene:
  - `Effect`: `Allow` (permitir);
  - `Action`: qué operaciones, por ejemplo `lambda:UpdateFunctionCode`;
  - `Resource`: sobre qué recursos, identificados por un ARN, el "nombre completo" de un recurso en AWS.
- **Mínimo privilegio.** Cada identidad recibe solo los permisos que necesita. Si una clave se filtra, el daño queda acotado.
- **Rol frente a usuario.** Un *rol* lo "asume" un servicio (Lambda asume su rol de ejecución). Un *usuario* es una identidad con claves (GitHub Actions usa `caseritoai-ci-deploy`).

| Archivo | Qué es | Quién lo usa | Por qué está así |
|---|---|---|---|
| `caseritoai-lambda-env.json` (ignorado por git) | Variables de entorno reales de producción | `infra/scripts/caseritoai_infra.py sincronizar` | Es la **fuente única** de configuración. Tiene secretos y por eso nunca va a git |
| `caseritoai-lambda-env.json.example` | Plantilla del anterior | Tú, para crearlo | Muestra todas las variables y su formato, sin secretos |
| `caseritoai-lambda-trust-policy.json` | *Trust policy*: dice que **el servicio Lambda** puede asumir el rol | `aws iam create-role` (README_DEPLOY §3 y §14.2) | Sin ella, Lambda no puede "ponerse" el rol y no arranca |
| `caseritoai-ci-policy.json` | Permisos del usuario `caseritoai-ci-deploy` (GitHub Actions) | `aws iam put-user-policy` | Solo puede subir imágenes a **un** repositorio ECR y cambiar el **código** de **dos** Lambdas. A propósito, **no** puede cambiar variables ni borrar nada |
| `caseritoai-operador-policy.json` | Permisos de quien opera `caseritoai_infra.py` (tú) | `aws iam put-user-policy` | Puede leer y cambiar las **variables** de las dos Lambdas y leer el inventario. No puede desplegar código ni borrar recursos |
| `caseritoai-function-url-cors.json` | CORS de la Function URL | `create-function-url-config` (§5) | CORS solo aplica a navegadores; la app móvil no lo necesita. Está en archivo y no inline porque PowerShell rompe el JSON inline |
| `caseritoai-ws-image-config.json` | Cambia el `CMD` de la imagen para la Lambda `caseritoai-ws` | `create-function --image-config` (§14.2) | Las dos Lambdas comparten **la misma imagen** y solo cambia el punto de entrada. Así hay un solo build |
| `caseritoai-ws-lambda-policy.json(.example)` | Permiso del rol de `caseritoai-ws`: `PutItem`/`DeleteItem` en la tabla de conexiones | `put-role-policy` (§14.2) | Esa Lambda solo registra y borra conexiones. No necesita más |
| `caseritoai-ws-management-policy.json(.example)` | Permiso del rol de `caseritoai-api` para **consultar** conexiones por negocio (`Query` en el índice `negocio_id-index`), borrar las que ya no existen y **enviar mensajes** (`execute-api:ManageConnections`) | `put-role-policy` (§14.4) | Es lo que permite a la API "empujar" avisos a los celulares |
| `caseritoai-cloudfront-distribution.json(.example)` | Configuración de CloudFront delante de la Function URL | `create-distribution` (§13.2) | `CachePolicyId 4135ea2d-…` es la política administrada **CachingDisabled**: una API **no** debe cachear respuestas. `OriginRequestPolicyId b689b0a8-…` es **AllViewerExceptHostHeader**: reenvía headers como `Authorization` pero no el `Host`, que Lambda rechazaría. `redirect-to-https` fuerza TLS. `PriceClass_100` usa solo los edges más baratos (América y Europa) |
| Cache policy `caseritoai-respeta-origen` (la crea `infra/scripts/cloudfront_cache.sh`) | Política de caché que **solo** guarda lo que el backend marca con `Cache-Control: s-maxage` | Behavior `/api/v1/suscripcion/planes` | `DefaultTTL 0`: sin header, no cachea, así que CloudFront nunca decide por su cuenta guardar un dato. La clave de caché no incluye headers, cookies ni query strings, por lo que todos comparten la misma copia; eso solo es correcto para lo público |
| `caseritoai-cloudfront-distribution-fix.json` | Copia usada para un `update-distribution` | §13.2 | Archivo temporal de un cambio pasado. Se puede ignorar |
| `arquitectura.md`, `ecs-task-definition.json` | **Obsoletos** (plan con ECS/RDS que nunca se usó) | — | Se conservan solo como historia |

**Por qué hay rutas `file://` en los comandos:** en PowerShell, pasar JSON *inline* a `aws` rompe las comillas. Con archivo, el JSON llega intacto.
