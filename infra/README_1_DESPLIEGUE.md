# README 1 — Despliegue de CaseritoAI, paso a paso

> Orden de lectura: **1 Despliegue** → [2 Verificación](README_2_VERIFICACION.md) → [3 Eliminación](README_3_ELIMINACION.md).
> Todos los comandos son para **PowerShell en Windows** y se ejecutan desde la raíz del repo: `C:\caseritoai\caseritoai`.

## [APRENDE] Cómo llega el código a producción

```
Tu PC ──git push──▶ GitHub ──Actions──▶ AWS (ECR → Lambda)  +  Neon (migraciones)
                                  └──▶ Google Play (Internal testing)
Variables y secretos: infra/aws/caseritoai-lambda-env.json ──caseritoai_infra.py──▶ Lambdas + GitHub
```

Hay **dos canales independientes**, y entender esto evita la mayoría de los errores:
1. **Código** (Python y la app): viaja con `git push` y lo despliegan los workflows de GitHub Actions.
2. **Configuración** (contraseñas, URLs, claves): viaja con `caseritoai_infra.py sincronizar`. **Nunca va en git.**

---

## Parte A — Desplegar la versión 2 sobre la infraestructura que ya existe

Esta es tu situación actual: AWS ya está montado y hay que llevar los cambios v2.

### Paso 0. Herramientas (una sola vez)

| Herramienta | Para qué | Comprobar |
|---|---|---|
| Git | Subir el código | `git --version` |
| Python 3.12 + venv del backend | Ejecutar `caseritoai_infra.py` y los tests | `python --version` |
| AWS CLI v2 | Hablar con AWS desde tu PC | `aws --version` |
| GitHub CLI | Secrets, activar workflows y ver deploys | `gh --version` y luego `gh auth login` |

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest fakeredis
cd ..
```

> [APRENDE] Un **venv** es un entorno de Python aislado por proyecto, para que las versiones de las librerías de CaseritoAI no choquen con las de otros proyectos.

### Paso 1. Identidad de AWS para operar (una sola vez)

[APRENDE] No uses tu usuario raíz ni el de CI. Crea un usuario **operador** con permisos mínimos (ver `infra/aws/LEEME_ARCHIVOS_AWS.md`). Hazlo desde una sesión con permisos de administrador:

```powershell
aws iam create-user --user-name caseritoai-operador --tags Key=Project,Value=caseritoai
aws iam put-user-policy --user-name caseritoai-operador --policy-name caseritoai-operador-policy --policy-document file://infra/aws/caseritoai-operador-policy.json
aws iam create-access-key --user-name caseritoai-operador
# Guarda la clave que aparece en un perfil con nombre:
aws configure --profile caseritoai      # región: us-east-1
$env:AWS_PROFILE = "caseritoai"         # todo lo que sigue en esta consola usa ese perfil
aws sts get-caller-identity             # debe decir ...user/caseritoai-operador
```

### Paso 2. Actualizar los permisos del usuario de CI

[APRENDE] El pipeline v2 lee la configuración de las Lambdas, hace un smoke test y, si algo falla, un rollback. Para eso necesita permisos nuevos. Este paso requiere permisos de administrador (el operador no puede tocar IAM, a propósito):

```powershell
aws iam put-user-policy --user-name caseritoai-ci-deploy --policy-name caseritoai-ci-deploy-policy --policy-document file://infra/aws/caseritoai-ci-policy.json --profile default
```

### Paso 3. Completar el archivo de configuración

Edita `infra\aws\caseritoai-lambda-env.json`. La plantilla, con el formato de cada variable, está en `caseritoai-lambda-env.json.example`, y en `infra/INTEGRACIONES.md` §2 dice de dónde sale cada credencial.

- ⚠️ `CULQI_PUBLIC_KEY` y `CULQI_SECRET_KEY` hoy son placeholders. Pon las claves `pk_live_`/`sk_live_` o déjalas así si ya están cargadas en el panel de admin. En el Paso 4 lo vas a ver.
- Agrega `"REDIS_TIMEOUT_SECONDS": "0.5"`, `"SESSION_CACHE_TTL_SECONDS": "900"` y `"VALIDAR_SESIONES": "true"`. Son opcionales: esos son sus valores por defecto.

### Paso 4. Verificar antes de tocar nada

```powershell
python infra\scripts\caseritoai_infra.py verificar
```

Debe terminar en **`0 error(es)`**. Revisa en especial estas líneas:
- **"Clave efectiva CULQI_SECRET_KEY"**: debe tener origen *BD* o *entorno*, nunca *NINGUNO*.
- **"Límite de dispositivos"**: si hay negocios excedidos, ajusta el límite en el panel antes de desplegar. Ver CHANGELOG §1.1.
- **Latencias**: Upstash debería responder en milisegundos; Neon puede tardar cerca de 1 s si estaba dormido.

### Paso 5. Llevar la configuración a AWS y GitHub

```powershell
python infra\scripts\caseritoai_infra.py sincronizar --github            # 1. simulación: lee el plan
python infra\scripts\caseritoai_infra.py sincronizar --aplicar --github  # 2. aplicar
```

[APRENDE] Fíjate en que `caseritoai-ws` reciba `SECRET_KEY` y `REDIS_URL` con **la misma huella** que la API. Sin eso, el pre-chequeo del pipeline bloquea el deploy.

### Paso 6. Reactivar el cron (el repo es público y GitHub lo apaga a los 60 días)

```powershell
gh workflow enable cron-suscripciones.yml -R hameaidata/caseritoai
gh workflow run cron-suscripciones.yml -R hameaidata/caseritoai   # una corrida para ponerse al día
```

### Paso 7. Probar en local y subir el código

```powershell
cd backend; $env:DEBUG="true"; python -m pytest -q tests; cd ..   # esperado: 40 passed
git checkout -b v2
git add CHANGELOG_V2.md backend .github infra frontend/app.json frontend/src/services/api.ts frontend/android/app/src/main/AndroidManifest.xml DIAGNOSTICO_DEPLOY.md README_DEPLOY.md
git status        # confirma que NO aparece ningún .env ni caseritoai-lambda-env.json
git commit -m "v2.0.0: sesiones con Redis, pipeline con tests/smoke test/rollback, herramientas de infraestructura"
git push -u origin v2
```

[APRENDE] Se sube primero a una **rama**: en `v2` solo corre el CI del frontend, no el deploy. Revisa el diff en GitHub y, cuando estés conforme, haz el merge a `main`. Eso dispara el despliegue:

```powershell
gh pr create -R hameaidata/caseritoai --base main --head v2 --title "v2.0.0" --body "Ver CHANGELOG_V2.md"
gh pr merge --merge -R hameaidata/caseritoai      # cuando lo hayas revisado
gh run watch -R hameaidata/caseritoai             # mira el deploy en vivo
```

### Paso 8. Qué pasa durante el deploy y qué hacer si falla

| Paso del workflow | Si falla… | Qué hacer |
|---|---|---|
| `tests` | No se tocó nada | Corrige el test en local y vuelve a subir |
| Pre-chequeo de variables | No se tocó nada | El mensaje dice qué variable falta. Corrígela en el JSON y repite el Paso 5 |
| Build / ECR | No se tocó nada | Revisa el log (normalmente una dependencia) |
| Migraciones | La BD pudo quedar a medias | Revisa el error de Alembic. Las Lambdas siguen con el código anterior |
| Smoke test | **Rollback automático** a la imagen anterior | Revisa CloudWatch (README 2, §4) |
| Dominio público (aviso) | El código está bien | Revisa el CNAME en Hostinger o CloudFront |

**Rollback manual** a cualquier versión anterior (cada deploy deja su imagen en ECR con el SHA del commit):

```powershell
$cuenta = aws sts get-caller-identity --query Account --output text
aws lambda update-function-code --function-name caseritoai-api --image-uri "$cuenta.dkr.ecr.us-east-1.amazonaws.com/caseritoai-api:<SHA>" --publish
aws lambda update-function-code --function-name caseritoai-ws  --image-uri "$cuenta.dkr.ecr.us-east-1.amazonaws.com/caseritoai-api:<SHA>" --publish
```

> Ese rollback requiere permisos de CI o de administrador. El operador, a propósito, no puede cambiar código.

### Paso 9. Verificar

Sigue el **[README 2 — Verificación](README_2_VERIFICACION.md)** completo.

### Paso 10. Android

El workflow genera el `.aab` y lo deja como artefacto, pero **Google Play lo rechazará** hasta migrar a Expo SDK 53+ por el requisito de páginas de 16 KB (ver CHANGELOG, Pendientes). Mientras tanto, la app que ya está instalada sigue funcionando con el backend v2.

---

## Parte B — Levantar todo desde cero (cuenta de AWS vacía)

Los comandos detallados de cada recurso están en `README_DEPLOY.md`. Este es el orden y el porqué de cada paso:

| # | README_DEPLOY | Qué se crea | [APRENDE] Para qué |
|---|---|---|---|
| 1 | §0 | Cuentas de Neon y Upstash (región **us-east-1**) | Base de datos y caché, fuera de AWS. Misma región = menor latencia |
| 2 | §1 | Repositorio ECR `caseritoai-api` | Almacén de las imágenes Docker |
| 3 | §2 | Primera imagen (build + push manual) | Lambda necesita una imagen para poder crearse |
| 4 | §3 | Rol `caseritoai-lambda-execution-role` | La identidad con la que corre la API (por ejemplo, para escribir logs) |
| 5 | §4 | Lambda `caseritoai-api` | La API (FastAPI con Mangum) |
| 6 | §5 | Function URL + permisos públicos | Una URL HTTPS para la Lambda sin pasar por API Gateway (más barato) |
| 7 | §6 | Log group en CloudWatch | Donde quedan los `print`/`logger` del backend |
| 8 | §7 + **este README, Pasos 3 a 5** | Variables de entorno | Configuración y secretos |
| 9 | §8 | Usuario `caseritoai-ci-deploy` (con `caseritoai-ci-policy.json` **v2**) | Identidad de GitHub Actions |
| 10 | §9 + `sincronizar --github` | Secrets de GitHub | Credenciales del pipeline. `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` y `AWS_REGION` se cargan a mano |
| 11 | `git push` a main | Primer deploy automático | Migraciones + código |
| 12 | §13.1 → §13.2 → §13.3 | Certificado ACM (us-east-1), CloudFront y el CNAME `caseritoai` en Hostinger | Dominio propio con HTTPS |
| 13 | §14.1 → §14.6 | DynamoDB, Lambda `caseritoai-ws`, API Gateway WebSocket y permisos | Tiempo real |
| 14 | §15 | Keystore y service account de Google Play | Build y publicación de Android |
| 15 | Este README, Paso 1 | Usuario `caseritoai-operador` | Operar la configuración día a día |

> [APRENDE] **Etiqueta todo** con `Project=caseritoai` (README_DEPLOY ya lo hace). Así `caseritoai_infra.py inventario` lo encuentra, y el README 3 puede borrarlo sin tocar recursos de otros proyectos.
