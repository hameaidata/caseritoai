# CaseritoAI — Changelog v2.0.0

**Fecha:** 28-nov-2026 · **Alcance:** endurecimiento del despliegue (backend, pipelines y build de Android), sin cambiar funcionalidad de negocio.

En el código, cada cambio está marcado con un comentario **`[v2]`**. Puedes encontrarlos todos con:

```bash
git grep -n "\[v2\]"
```

---

## 0. Antes de hacer `git push` (obligatorio)

> 📘 **La guía completa y actualizada es `infra/README_1_DESPLIEGUE.md`** (Parte A). Esta sección es un resumen.

El pipeline v2 **bloquea el deploy** si la configuración de producción está mal, en vez de desplegar y romper. Por eso, antes del primer push haz esto:

1. **`SECRET_KEY` en `caseritoai-ws`**: es muy probable que esa función no la tenga, porque `README_DEPLOY.md` §14.2 la creaba sin variables. Sigue el bloque **[v2]** de §14.2 para copiarla desde `caseritoai-api`.
2. **Política IAM unificada**: vuelve a aplicarla al usuario de CI (agrega `caseritoai-ws` y `GetFunctionUrlConfig`, que el smoke test y el rollback necesitan):
   ```powershell
   aws iam put-user-policy --user-name caseritoai-ci-deploy --policy-name caseritoai-ci-deploy-policy --policy-document file://infra/aws/caseritoai-ci-policy.json
   ```
3. **Cron**: GitHub → Actions → *"Cron diario — revisar vencimientos de suscripción"*. Si aparece *"This scheduled workflow is disabled"*, pulsa **Enable workflow** y luego **Run workflow** para ponerte al día con los vencimientos pendientes.
4. **Secret `API_URL`** de GitHub = `https://caseritoai.hameraidata.com`.
5. *(Opcional)* Crea la Variable de Actions `EXPO_PUBLIC_WS_URL`. Si no existe, v2 usa el endpoint de producción conocido.

> Ten en cuenta que el `push` a `main` dispara **los dos** pipelines (backend y build de Android), porque v2 toca `backend/**` y `frontend/app.json`. El build de Android va a generar el `.aab`, pero **la subida a Play fallará** hasta migrar a Expo SDK 53+ (requisito de 16 KB, ver Pendientes). Es lo esperado.

---

## 1. Backend

| # | Archivo | Cambio | Por qué |
|---|---|---|---|
| B1 | `backend/app/core/config.py` | `SECRET_KEY` ya no tiene valor aleatorio por defecto. Con `DEBUG=false` la app **no arranca** sin una clave de ≥ 32 caracteres; con `DEBUG=true` se genera una temporal. | En Lambda, la clave aleatoria cambiaba en cada cold start (sesiones invalidadas al azar) y era distinta en `caseritoai-ws` (WebSocket siempre en 401). |
| B2 | `config.py` | `class Config` (Pydantic v1, deprecado) pasa a `model_config = SettingsConfigDict(..., extra="ignore")`. | Quita el warning de deprecación. Las variables viejas en `.env` o en la Lambda ya no rompen el arranque. |
| B3 | `config.py`, `requirements.txt` | ~~Eliminar Redis~~ → **Corregido: Redis se reincorpora y ahora sí se usa** para las sesiones (ver sección 1.1). Se revisaron las 64 versiones del historial: hasta v1, Redis solo existía como variable de configuración y nunca tuvo código que lo usara. | — |
| B4 | `config.py` | `APP_VERSION` sube de `1.0.0` a **`2.0.0`**. | `/health` devuelve la versión, y el smoke test la usa para confirmar que corre el código nuevo. |
| B5 | `backend/app/main.py` | CORS con `allow_credentials=False`. | La app usa JWT en el header, no cookies. `"*"` + `credentials=True` es una combinación insegura o inválida. |
| B6 | `backend/tests/test_config_v2.py` (nuevo) | 7 tests de la validación de producción. | Evitan que alguien vuelva a introducir el default aleatorio. **Resultado: 27/27 tests OK** (40/40 con las sesiones). |

## 1.1 Sesiones con Redis (corrección de seguridad + velocidad)

**Problema encontrado en v1:** las sesiones se guardaban en Postgres (`sesiones_usuario`), pero **ningún request las verificaba**. Solo se validaba la firma del JWT, así que:

- **Cerrar sesión** no invalidaba el token: seguía funcionando hasta 7 días.
- **Cambiar o recuperar la contraseña** "cerraba todos los dispositivos" solo en la tabla.
- **El admin** "expulsaba dispositivos" o "cerraba sesiones" de un usuario, pero esos celulares seguían operando.
- **El límite de dispositivos por negocio** no se cumplía en la práctica.

**Solución v2.** Postgres sigue siendo la fuente de verdad y Redis es la capa rápida:

| # | Archivo | Cambio |
|---|---|---|
| S1 | `app/services/sesion_cache.py` (nuevo) | `cai:sess:{sha256(token)}` marca una sesión activa (TTL ≤ 15 min, así se reconfirma contra Postgres periódicamente). `cai:rev:{sha256(token)}` es la lápida de una sesión revocada (TTL = vida del token). Timeouts de 0,5 s: si Upstash falla, se cae a Postgres. El cliente async se crea por event loop (requisito de Mangum en Lambda) y **se reutiliza entre invocaciones** (verificado). |
| S2 | `app/api/v1/deps.py` | `get_current_usuario` ahora **valida la sesión en cada request**. Si Redis dice que está activa, se acepta sin consultar `sesiones_usuario`. Si hay lápida, responde **401 inmediato**. Si Redis no la conoce o no responde, consulta Postgres (activa, sin vencer y del mismo usuario) y vuelve a cachearla. |
| S3 | `app/api/v1/endpoints/auth.py` | Login y registro cachean la sesión nueva **después del commit**. Las sesiones expulsadas por el **límite de dispositivos** se revocan de verdad. **Logout**, **cambiar contraseña** y **confirmar recuperación** revocan en Redis. |
| S4 | `app/api/v1/endpoints/admin.py` | **Expulsar dispositivo**, **cambiar la contraseña de un usuario** y **desactivar usuario** revocan en Redis. |
| S5 | `app/websocket_handler.py` | En `$connect` se rechaza el token si tiene lápida en Redis. **No se abre conexión a Neon**, se mantiene la decisión original. Si no hay Redis, se permite la conexión (el WebSocket solo envía avisos de refresco; los datos los protege la API). |
| S6 | `app/core/security.py` | `hash_token()` está centralizado (lo usan auth, deps y websocket). |
| S7 | `config.py` | `REDIS_URL` (vacío = modo solo-Postgres), `REDIS_TIMEOUT_SECONDS=0.5`, `SESSION_CACHE_TTL_SECONDS=900` y `VALIDAR_SESIONES=true` (interruptor de emergencia: con `false` vuelve el comportamiento v1 sin redeploy). |
| S8 | `tests/test_sesiones_v2.py` (nuevo) | 13 tests con `fakeredis`: camino rápido sin Postgres, lápida, cache miss y recalentado, sesión vencida, token de otro usuario, Redis caído (responde en menos de 3 s) y modo sin Redis. **Total: 40/40 OK.** |
| S9 | Pipeline | Instala `fakeredis` para los tests. El pre-chequeo **avisa** si falta `REDIS_URL` y **falla** si no usa TLS (`rediss://`). |

**Qué va a notar el usuario al desplegar:**

- Cerrar sesión, cambiar la contraseña o ser expulsado desconecta **de verdad**. La app ya manejaba el 401: borra el token y lleva al login.
- Si un negocio tiene más dispositivos conectados que su límite (`max_dispositivos_por_negocio`), los más antiguos que ya figuraban como expulsados en la tabla **van a tener que volver a iniciar sesión**. 🔎 Revisa ese valor en el panel de admin antes de desplegar.
- Los tokens emitidos antes de v2 siguen funcionando, porque todos tienen su fila en `sesiones_usuario` desde el login.

**Variables a configurar:** `REDIS_URL` (Upstash, `rediss://…`) en **las dos** Lambdas. Ver `README_DEPLOY.md` §14.2.

## 1.2 Integraciones de infraestructura

Guía completa en **`infra/INTEGRACIONES.md`**.

| # | Archivo | Cambio |
|---|---|---|
| I1 | `infra/scripts/caseritoai_infra.py` (nuevo) | **`verificar`**: valida el formato de todas las variables y prueba la conexión real (con latencia) con Neon, Upstash, OpenAI, Culqi, correo, las dos Lambdas, DynamoDB, API Gateway y el dominio público. Informa las **claves efectivas** de Culqi y OpenAI (la BD tiene prioridad sobre el entorno) y cuántos negocios superan su límite de dispositivos. **`sincronizar`**: lleva `caseritoai-lambda-env.json` a las dos Lambdas (y con `--github` a los secrets de GitHub). Simula por defecto, hace merge, bloquea la rotación accidental de `SECRET_KEY`, no sube placeholders y nunca imprime secretos. |
| I2 | `infra/scripts/test_caseritoai_infra.py` (nuevo) | Tests con AWS simulado (moto). **7/7 OK.** |
| I3 | `infra/aws/caseritoai-operador-policy.json` (nuevo) | Permisos IAM mínimos para quien opera la herramienta (usuario `caseritoai-operador`). Son distintos de los de CI, que no puede modificar variables. |
| I4 | `infra/aws/caseritoai-lambda-env.json.example` | Plantilla completa: agrega las variables de sesiones v2, `WS_MANAGEMENT_ENDPOINT` y correo SMTP. |
| I5 | `caseritoai_infra.py inventario` (nuevo, solo lectura) | Lista todos los recursos de CaseritoAI en AWS con sus IDs (por nombre y por tag `Project=caseritoai`) y marca como **AJENA** la distribución de CloudFront de la landing. |
| I6 | **Guías nuevas** | `infra/README_1_DESPLIEGUE.md` (paso a paso), `infra/README_2_VERIFICACION.md` (comprobación por niveles y diagnóstico por síntoma), `infra/README_3_ELIMINACION.md` (borrado solo de CaseritoAI, en orden de dependencias) y `infra/aws/LEEME_ARCHIVOS_AWS.md` (qué es cada JSON de IAM/CloudFront). |
| I7 | **Comentarios `[APRENDE]`** | Explican qué es y por qué está así cada pieza: workflows, `Dockerfile.lambda`, `lambda_handler.py`, `websocket_handler.py`, `db/base.py`, `config.py`, `deps.py`, `realtime_service.py`, `sesion_cache.py` y `caseritoai_infra.py`. Buscar con `git grep -n "\[APRENDE\]"`. |

⚠️ **Hallazgo:** en `infra/aws/caseritoai-lambda-env.json` (archivo local con los valores reales), las claves de Culqi son placeholders sin llenar. Ver `infra/INTEGRACIONES.md` §2.

## 1.3 Caché y compresión

**Por qué NO se cachea toda la API:** se revisaron los 30 endpoints GET. Todos, salvo `/health`, `/` y `/api/v1/suscripcion/planes`, requieren sesión y devuelven datos **privados de cada negocio** (clientes, ventas, inventario, reportes). Cachearlos en CloudFront sin la sesión en la clave haría que una bodega reciba los datos de otra. Con la sesión en la clave, el hit rate sería casi 0 % y los datos podrían quedar desactualizados, que es justo lo que el tiempo real evita. La app tampoco descarga archivos estáticos desde la API: imágenes, JavaScript y fuentes van dentro del APK.

| # | Archivo | Cambio | Efecto |
|---|---|---|---|
| C1 | `backend/app/main.py` | `GZipMiddleware` (respuestas de 1 KB o más) | Una lista de 300 clientes pasa de 12.091 B a **1.483 B (88 % menos)**: respuestas más rápidas y menos datos móviles. CloudFront no comprime con CachingDisabled, por eso comprime el origen |
| C2 | `backend/app/main.py` | Middleware: toda respuesta sin `Cache-Control` sale con **`no-store`** | Defensa en profundidad: aunque alguien cambie la caché de CloudFront por error, ningún dato privado queda guardado |
| C3 | `backend/app/api/v1/endpoints/suscripcion.py` | `/planes` responde con `Cache-Control: public, max-age=300, s-maxage=300` | Es lo único público e igual para todos. Un cambio de precio tarda como máximo 5 min en verse |
| C4 | `infra/scripts/cloudfront_cache.sh` (nuevo) | Crea la cache policy **`caseritoai-respeta-origen`** (DefaultTTL **0**, MaxTTL 3600, gzip y brotli, sin headers, cookies ni query en la clave) y un **behavior solo para `/api/v1/suscripcion/planes`**. Modos `plan` / `aplicar` / `verificar` / `revertir`, con respaldo | Con DefaultTTL 0, CloudFront **solo cachea lo que el backend marca** con `s-maxage`. El behavior por defecto de la API no cambia |
| C5 | `backend/tests/test_cache_v2.py` (nuevo) | 6 tests: `no-store` por defecto (incluso en los 401), `/planes` cacheable, gzip en respuestas grandes y no en las chicas, y gzip a través de Mangum como en Lambda | **46/46 OK** |

**Orden recomendado:** primero desplegar el backend v2 (C1–C3) y después correr `bash cloudfront_cache.sh aplicar` en CloudShell. Si se aplica antes, no pasa nada malo: con el backend v1, `/planes` no manda `s-maxage`, y CloudFront simplemente no cachea.

**Lo que sí sería contenido estático cacheable** (pendiente, ver §6): el logo y los QR de Yape y Plin hoy viajan en base64 dentro de un JSON privado. Moverlos a S3, con URLs que incluyan un hash, permitiría servirlos desde CloudFront con caché de largo plazo.

## 1.4 Eliminación de cuenta (política de Google Play) — v2.1

| # | Archivo | Cambio | Por qué |
|---|---|---|---|
| E1 | `alembic/versions/0009_eliminacion_cuenta.py`, `models/negocio.py` | Columna `negocios.eliminacion_programada_para` (nullable + índice). | Guarda la fecha del borrado definitivo. |
| E2 | `services/cuenta_service.py` | **Dueño:** desactiva el negocio y a todos sus usuarios, revoca sesiones y programa el borrado a 30 días. **Empleado:** se anonimiza y desactiva. **Superadmin:** no se puede eliminar. `purgar_negocios_vencidos` borra las 24 tablas de hijo a padre, en una transacción por negocio. | Play exige poder borrar la cuenta desde la app y desde la web. Los 30 días evitan pérdidas por error. |
| E3 | `endpoints/cuenta.py` | `POST /cuenta/eliminar` (con sesión), `POST /cuenta/eliminar-web` y `POST /cuenta/cancelar-eliminacion` (públicos, con email y contraseña). | App y web usan la misma lógica. |
| E4 | `app/web_publica.py` | `GET /privacidad` y `GET /eliminar-cuenta`: páginas HTML públicas con caché de 1 h en CloudFront. | Son las dos URLs que pide el formulario de Play Console. |
| E5 | `endpoints/cron.py` | El cron diario, después de revisar suscripciones, purga los negocios vencidos. | El borrado definitivo no depende de nadie. |
| E6 | `scheduler_service.py` | Las suscripciones de negocios inactivos ya no generan avisos ni cobros. | Un negocio en eliminación no debe recibir correos. |
| E7 | `auth.py` | El login de un negocio en eliminación responde 403 con la fecha y cómo recuperarlo. | Mensaje claro en vez de "credenciales inválidas". |
| B1 | `auth.py` `_get_max_dispositivos` | `... or 3` | **Bug previo:** si la configuración tenía `NULL`, el login daba 500 (TypeError). |
| B2 | `core/security.py` | Cada token lleva un `jti` aleatorio. | **Bug previo:** dos logins en el mismo segundo generaban el mismo token, lo que causaba UniqueViolation y un 500. |

**Verificación:** `test_cuenta_v2.py` corre contra un Postgres real (se salta sin `TEST_DATABASE_URL`). Cubre el flujo completo del dueño (programar, token viejo → 401, login → 403, cancelar, purgar a cero sin tocar otro negocio), el del empleado y el bloqueo del superadmin. Resultado de la suite: 48 pasan, 4 se saltan sin base de datos; con base de datos pasan 4 de 4, estable en 3 corridas.

## 1.5 Recuperación de contraseña: pruebas y blindaje — v2.1

Nuevo `tests/test_recuperacion_v2.py`: 6 pruebas contra un Postgres real, con un buzón falso (monkeypatch) para leer el código que llegaría por correo.

| Prueba | Antes de v2.1 | Ahora |
|---|---|---|
| Flujo completo: cambia la contraseña, cierra todas las sesiones, el código es de un solo uso y se guarda en BD solo como hash | ✅ | ✅ |
| Anti-enumeración: correo inexistente, empleado o admin inactivo reciben la misma respuesta y no se envía nada | ✅ | ✅ |
| Código incorrecto, vencido (más de 15 min), contraseña corta o código usado con otro correo → rechazados | ✅ | ✅ |
| **Fuerza bruta:** tras 5 códigos fallidos, el correcto ya no sirve | ❌ intentos ilimitados | ✅ |
| **Pedir un código nuevo invalida el anterior** | ❌ todos seguían valiendo | ✅ |
| **Máximo 3 correos por usuario cada 15 minutos** | ❌ sin límite | ✅ |

| # | Archivo | Cambio | Por qué |
|---|---|---|---|
| R1 | `alembic/versions/0010_intentos_recuperacion.py`, `models/recuperacion.py` | Columna `tokens_recuperacion.intentos` (por defecto 0). | Contar los intentos fallidos de cada código. |
| R2 | `endpoints/auth.py` `confirmar_recuperacion` | Busca el código vigente del usuario (con `FOR UPDATE`), lo compara con `hmac.compare_digest` y suma 1 por cada fallo. Al quinto fallo invalida el código y responde *"Demasiados intentos. Solicita un código nuevo."* | Con 1.000.000 de combinaciones y 15 min de vigencia, un atacante que conociera el correo podía adivinar el código. Ahora su probabilidad es de 5 en 1.000.000. |
| R3 | `endpoints/auth.py` `recuperar_password` | Usa `secrets` en vez de `random` para generar el código. Invalida los códigos pendientes. Tope de 3 correos cada 15 min, con la misma respuesta genérica. | `random` es predecible. Varios códigos vivos multiplicaban las chances del atacante. Sin el tope, se podía inundar la bandeja de alguien y gastar la cuota de Gmail. |
| R4 | `tests/test_cache_v2.py` | Fixture que restaura la BD real después de cada test. | **Bug de los tests:** la BD falsa se quedaba puesta y rompía los tests de integración que corrían después. |
| R5 | `deploy-caseritoai.yml` (job `tests`) | Servicio `postgres:16` desechable + `alembic upgrade head` antes de pytest. | Los 10 tests de integración ahora corren en CI (antes se saltaban), y de paso se prueba que todas las migraciones aplican desde cero. |

**Resultado:** 58 de 58 con BD (estable en 2 corridas); sin BD, 48 pasan y 10 se saltan.
La app no necesita cambios: ya muestra el `detail` del servidor en la alerta.

## 1.6 Culqi: pagos con 3D Secure — v2.1

**Problema:** Culqi responde **HTTP 200** (no 201) cuando el banco exige 3D Secure, que Culqi declara obligatorio. El backend trataba todo lo que no fuera 201 como rechazo (402), así que **toda tarjeta que pidiera 3DS fallaba**.

| # | Archivo | Cambio |
|---|---|---|
| Q1 | `schemas/suscripcion.py` | `PagarSuscripcionRequest` acepta `device_finger_print_id` y `authentication_3DS` (eci, xid, cavv, protocolVersion, directoryServerTransactionId). |
| Q2 | `endpoints/suscripcion.py` `/pagar` | 200 de Culqi → responde `{"requiere_3ds": true}` **sin activar nada**. El reintento envía `authentication_3DS` con el mismo token y la misma huella. La huella va en `antifraud_details`. |
| Q3 | `endpoints/suscripcion.py` `/pagar` | **Renovación anticipada:** si el plan sigue vigente, los 30 días se suman al vencimiento actual (antes se contaban desde hoy y el cliente perdía días pagados). |
| Q4 | `components/common/CulqiCheckout.tsx` | Carga Culqi3DS: genera la huella, muestra la validación del banco (`initAuthentication`) y devuelve `parameters3DS`. El WebView corre con `baseUrl` = nuestro dominio (Culqi3DS exige el mismo origen y un `returnUrl` real). Cierra el Checkout tras el token (`Culqi.close()`) y bloquea el cierre del modal mientras se cobra. |
| Q5 | `SuscripcionScreen.tsx`, `api.ts` | La pantalla delega el cobro al componente; `pagar()` envía la huella y el 3DS, con timeout de 30 s. |
| Q6 | `tests/test_culqi_v2.py` | 5 pruebas con un Culqi simulado: cobro directo (monto calculado en el servidor, clave secreta solo en el backend), 3DS en dos pasos, rechazo del banco, renovación anticipada y validación del 3DS incompleto. |

Tarjetas de prueba con 3DS: ver la tabla de Culqi en *docs.culqi.com → Tarjetas de prueba*. Para 3DS hay que usar el correo `review@culqi.com`.

## 1.7 Reportes para el contador — v2.1

Cinco reportes mensuales en PDF (A4) y Excel, según el diseño aprobado en el lienzo «CaseritoAI — Reportes contables».

| Reporte | Contenido | Cuadra con |
|---|---|---|
| Estado de resultados | Ventas contado + crédito − costo de ventas = utilidad bruta. Comparación con el mes anterior, desglose por medio de pago y 6 meses de tendencia. Espacio para firmas | Costo de ventas = reporte 4 · Saldo por cobrar = reporte 3 |
| Registro de ventas | Cada operación con base, IGV y total. Anuladas en cero para no romper la correlación. Incluye los fiados directos | Total = ventas del reporte 1 |
| Cuentas por cobrar | Antigüedad por cliente (0–30, 31–60, 61–90, +90), pagos aplicados FIFO, movimiento del mes | Saldo final = reporte 1 |
| Inventario valorizado | Por categoría y por producto al costo promedio. Conciliación inicial + compras − costo de ventas ± ajustes = final | Compras = reporte 5 (kardex) |
| Registro de compras | Facturas con RUC (crédito fiscal) separadas de boletas y compras sin comprobante; pagos y saldo con proveedores | — |

**Criterios** (`app/services/reportes_contables_datos.py`): mes calendario en hora de Perú (UTC−5); costo de ventas desde el kardex; inventario de fechas pasadas reconstruido desde el valor actual menos el kardex posterior; IGV solo de productos gravados (precio con IGV incluido ÷ 1.18); en régimen NRUS no se desagrega IGV.

| Archivo | Cambio |
|---|---|
| `alembic/versions/0011_datos_fiscales_negocio.py`, `models/negocio.py` | `negocios.ruc`, `direccion`, `regimen_tributario` |
| `services/reportes_contables_datos.py` · `_formato.py` · `reportes_contables.py` | Cálculo, PDF (reportlab, «Página X de Y» y encabezado en cada hoja) y Excel (totales con fórmulas `=SUM`) |
| `endpoints/reportes.py` | `GET /reportes/contables/{resultados|ventas|cobrar|inventario|compras}?anio&mes&formato=pdf|excel` (solo admin) |
| `endpoints/negocio.py` | `GET/PATCH /negocio/datos-fiscales` (valida RUC de 11 dígitos y régimen) |
| `frontend/app/reportes-contables.tsx` | Pantalla nueva: selector de mes, datos fiscales editables, PDF/Excel de cada reporte → menú de compartir |
| `frontend/app/(tabs)/reportes.tsx` | La tarjeta «Reporte General» se reemplaza por el acceso a «Reportes para el contador» |
| `tests/test_reportes_contables_v2.py` | Un mes real por la API (compras con y sin factura, contado, crédito, fiado directo, pago, anulación, merma): cada cifra, los cuadres cruzados, hora de Lima, NRUS, PDF/Excel y datos fiscales |

**PDF idéntico al diseño aprobado:** tipografía IBM Plex Sans incluida en `backend/app/assets/fonts/` (licencia OFL), miles con espacio (`18 450.00`), las mismas medidas, reglas y espaciados del lienzo (A4 794×1123 px → 1 px = 0.75 pt) y firmas pegadas al pie del estado de resultados. Se comparó visualmente página por página contra los PDF exportados del diseño.

**Bug encontrado por los tests:** `SUM(...) FILTER` devuelve NULL (no 0) cuando todas las líneas de una venta son exoneradas, y se le calculaba IGV a productos exonerados. Corregido con `COALESCE`.

## 1.8 Control de dispositivos conectados (límite del plan) — v2.1

**Problema:** un solo celular aparecía 2-3 veces en *Panel de administración → Dispositivos* y podía llenar todos los cupos del plan. Causa raíz: la app borra el token en cada arranque desde cero **sin cerrar la sesión en el servidor**, y el límite contaba sesiones, no dispositivos. Además se contaban sesiones vencidas, "(este dispositivo)" comparaba el usuario, se mostraba la IP, y cualquier administrador podía subirse el límite con `PATCH /negocio/configuracion`.

**Reglas nuevas** (`app/services/dispositivos.py`, migraciones `0012` y `0013`):
- **Un dispositivo** = el teléfono (`X-Device-Id`, hash del Android ID; cambiar de WiFi a datos no lo vuelve otro). Con la app anterior: mismo usuario + misma IP. No se agrupa por IP entre usuarios distintos (5 empleados en el mismo WiFi son 5 dispositivos).
- El mismo dispositivo que entra N veces ocupa **1 cupo** (la sesión nueva reemplaza la anterior).
- Plan lleno + dispositivo nuevo → **se rechaza** (HTTP 409, `codigo: LIMITE_DISPOSITIVOS`), no se saca a nadie. Mensaje: "Tu plan permite N dispositivos… cierra sesión en otro o pide al administrador que expulse uno".
- **Alerta** por correo a los administradores del negocio (máx. 1 cada 30 min) y aviso en el panel. **Sin IP**.
- Solo un **administrador** puede pedir "Cerrar el más antiguo y entrar" (para no quedarse fuera del panel).
- Sesiones vencidas no cuentan. Candado por negocio (`pg_advisory_xact_lock`): dos ingresos simultáneos no pueden pasarse del límite.
- Bajar a un plan con menos dispositivos deja conectados los más recientes (siempre el que pagó).
- El límite solo lo cambia el pago del plan o el superadmin.
- La IP nunca se muestra (panel, listas, correos).
- **App:** cierra la sesión en el servidor al arrancar desde cero, envía la identidad del teléfono, muestra el diálogo del límite y "X de N dispositivos de tu plan en uso".
- Pruebas: `tests/test_dispositivos_v2.py` (12 casos contra Postgres real).
- **Play Console:** Seguridad de los datos → "Dispositivo u otros IDs" (ver `PLAY_CONSOLE.md` §3).

## 1.9 Clientes compartidos entre celulares, "Error al guardar" y lentitud — v2.1

**Clientes** (`endpoints/clientes.py`, `schemas/cliente.py`):
- El celular se normaliza (solo dígitos, sin +51/0051): "+51 987 654 321" de la agenda y "987654321" son el mismo cliente. Números imposibles → mensaje claro (422), no "Error al guardar".
- Duplicado → "Ya existe un cliente con ese celular: Rosa Pérez". También al editar.
- Código `CLI-xxxxxx` = mayor número del negocio + 1, con candado por negocio (dos celulares guardando a la vez no repiten código).
- Crear **y editar** avisa en tiempo real a los demás celulares **del mismo negocio** (`cliente_creado`, `cliente_actualizado`). Privacidad: el mismo celular puede ser cliente de dos bodegas; ninguna ve ni edita el de la otra (probado).

**Rendimiento:**
- `realtime_service.notificar_negocio`: antes bloqueaba el servidor en cada guardado (cliente boto3 nuevo cada vez + envíos en serie) y un error de red devolvía "Error al guardar" aunque el dato SÍ se guardó. Ahora: clientes reutilizados, envíos en paralelo en un hilo, tope de 3 s y nunca rompe el guardado.
- `sesion_cache`: si Redis falla, se pausa 60 s y se valida en Postgres (antes cada petición volvía a esperar a Redis). La revocación se intenta siempre.
- `app/core/medicion.py`: cada petición registra en CloudWatch tiempo total, tiempo en BD y consultas, y responde con `Server-Timing`. Ver con `python infra/scripts/caseritoai_infra.py rendimiento`.

**App:** mensajes de error reales en todas las pantallas de guardado (`mensajeErrorApi`), contactos normalizados igual que el backend, y la lista/perfil de clientes se refrescan cuando otro celular crea o edita.

Pruebas: `tests/test_clientes_v2.py` (15 casos).

## 1.10 Planes en tabla, cuenta Culqi por plan y minutos de voz — v2.1

**Tablas nuevas** (migración `0014`, `app/models/plan.py`), sembradas con los datos actuales:
- `cuentas_culqi`: a qué cuenta entra el dinero. La clave secreta solo se copia si tiene formato Culqi (`sk_test_`/`sk_live_`), nunca vuelve completa por la API y no se acepta otra clave (p. ej. la de OpenAI).
- `planes`: nombre, precio (IGV incluido), dispositivos, días, **minutos de voz al mes**, cuenta Culqi, activo, destacado, orden. Siembra (prioridad: que el cliente no se quede sin voz): Bodega 600 min, Local 3 1500, Local 5 2400, Empresa 4500 (≈ 150 comandos de voz por celular al día).
- `modelos_ia`: precio de cada modelo de OpenAI y fecha en que OpenAI lo apaga (gpt-4o y gpt-4o-mini el 14-ene-2027; whisper-1 el 26-feb-2027).
- `consumo_ia`: cada uso de voz (segundos de audio medidos en el servidor, tokens, costo USD, modelo). **Nunca se borra**: al purgar un negocio solo se anonimiza el usuario.
- `configuracion_sistema`: `modelo_transcripcion`, `modelo_interpretacion` (cambiables sin desplegar) y `trial_plan_id`.
- `suscripciones` y `pagos_suscripcion`: plan pagado, minutos incluidos al pagar y cuenta Culqi que recibió el dinero.

**Reglas:**
- `/suscripcion/planes`, `/pagar`, la solicitud manual y la confirmación del superadmin leen la tabla. Se cobra el precio del plan en la cuenta Culqi del plan; un plan inactivo no se vende. Quien ya pagó conserva precio y minutos hasta renovar.
- Minutos de voz por ciclos de 30 días. Al agotarse: 402 `VOZ_AGOTADA`; la voz se bloquea, el resto de la app sigue. Al **administrador** se le ofrece "Mejorar plan"; al empleado, avisar al administrador. Un negocio con clave OpenAI propia no tiene límite (paga su consumo).
- **Prueba gratuita = plan completo** (`trial_plan_id`: dispositivos y minutos, sin tope diario de operaciones). Al terminar los días se corta y se ofrece el plan.
- Interpretación de voz de clientes y proveedores: de gpt-4o a `modelo_interpretacion` (gpt-4o-mini por defecto, ~16 veces más barato, el que ya usaba ventas).
- `/admin/sistema` ya no devuelve claves completas, ignora las enmascaradas y rechaza una clave secreta de Culqi con otro formato.
- Endpoints de superadmin: `/sistema/planes`, `/sistema/cuentas-culqi`, `/sistema/modelos-ia`, `/sistema/ia`, `/sistema/consumo-ia` (rentabilidad por negocio). Negocio: `/suscripcion/consumo-voz`.
- `infra/scripts/probar_openai.py --voz`: prueba real de cada modelo con el código de producción antes de cambiarlo.

**App:** pantalla "Planes, cobro Culqi e IA" (Sistema → botón), minutos de voz en Suscripción, mejora de plan con plan activo para el admin, aviso único de voz agotada.

Pruebas: `tests/test_planes_v2.py` (13 casos). Tabla de costo y ganancia por plan: Sheet «CaseritoAI — Costo y ganancia por plan».

## 1.11 Precio automático de los planes — v2.1

Migración `0015`: tabla `parametros_precio` (una fila: tipo de cambio, segundos y tokens por comando, retención a no domiciliados, IGV, Culqi, renta, costo fijo mensual, clientes estimados, uso de minutos, margen objetivo, cargo por dispositivo), columna `planes.precio_automatico` y función `calcular_precio_plan_cents(dispositivos, minutos)`.
- Trigger en `planes`: si `precio_automatico`, el precio lo calcula Postgres al crear el plan o cambiar dispositivos o minutos (un precio escrito a mano se ignora). Termina en .90.
- Triggers en `parametros_precio`, `modelos_ia` y en el modelo en uso de `configuracion_sistema`: recalculan todos los planes automáticos.
- Un margen imposible para los costos se rechaza (400 en la API).
- Planes sembrados: Bodega 1 disp./600 min S/49.90, Local 3 disp./1500 min S/91.90, Local 5 disp./2400 min S/133.90, Empresa 10 disp./4500 min S/233.90. La app los lee de la tabla (`/suscripcion/planes`).
- API superadmin: `GET/PATCH /sistema/parametros-precio`, `GET /sistema/precio-simulado`. App: interruptor "Precio automático" con el precio calculado al vuelo y editor "Fórmula de precio automático".

## 1.12 Prueba gratuita de 3 días — v2.1

- `configuracion_sistema.trial_days = 3` y plan de prueba = Bodega (1 celular) (migración 0015). Aplica a los negocios que se registren desde el deploy; cada suscripción guarda sus días de prueba al registrarse.
- Durante la prueba la **voz es ilimitada** (`planes_service.cupo_voz`: `ilimitado_prueba`) y no hay tope diario de operaciones. El consumo igual se registra en `consumo_ia`.
- Al terminar la prueba sin suscribirse se bloquea **toda la app** (reportes y voz incluidos), solo queda iniciar sesión y suscribirse. `bloquear_si_suscripcion_vencida` ahora aplica el vencimiento en el momento (prueba o plan pagado), no solo al iniciar sesión o en el job diario.
- Al suscribirse se habilitan los dispositivos y minutos de voz del plan elegido.

## 1.13 Identificación fiscal obligatoria, única y por país — v2.1

- **Países**: Perú (por defecto), Chile, Bolivia y Colombia. Cualquier otro país → 422 "CaseritoAI está disponible en Perú, Chile, Bolivia y Colombia". Columna `negocios.pais` (`PE` por defecto, con check `ck_negocios_pais`); los negocios existentes quedan como Perú.
- El registro pide el **país** y el número fiscal (obligatorio), validado en `app/services/identidad_fiscal.py` (la app usa la misma lógica en `src/utils/ruc.ts`):

  | País | Nombre | Regla | Se guarda | Tipo |
  |---|---|---|---|---|
  | PE | RUC | 11 dígitos, prefijo 20/10/15/16/17, control módulo 11 | `20131312955` | 20 jurídica, 10/15/17 natural |
  | CL | RUT | 7-8 dígitos + DV (0-9 o K), módulo 11 pesos 2..7 | `76123456-K` | cuerpo ≥ 50.000.000 jurídica |
  | CO | NIT | 6-15 dígitos + DV (pesos DIAN 3,7,13,17…) | `900123456-7` | 9 dígitos que empiezan en 8/9 jurídica |
  | BO | NIT | 7-13 dígitos, código de tipo en los dígitos 3.º-2.º desde el final | `1020703023` | 01 natural, 02 jurídica, 03 unipersonal, 04 extranjera |

  Se aceptan puntos, espacios y guiones al escribir.
- **Único dentro del país**: índice `ux_negocios_pais_ruc (pais, ruc)` (migración 0016 crea el índice único por RUC y la 0017 agrega `pais` y lo cambia a (pais, ruc)). El mismo número en dos países distintos son contribuyentes distintos. Repetido → 409 "Ya existe un negocio registrado con ese RUC/RUT/NIT…".
- Datos fiscales (`/negocio/datos-fiscales`): valida con el país del negocio, no permite el número de otro negocio (409) ni quitarlo (400); devuelve `tipo_contribuyente`, `pais` y `etiqueta_id`. El país no se cambia después del registro.
- Reportes para el contador: la cabecera muestra "RUC/RUT/NIT número" según el país.
- App: selector de país en el paso 1 del registro (Perú marcado), el campo cambia a RUC/RUT/NIT con su ejemplo y muestra el tipo de contribuyente; el celular acepta desde 8 dígitos (Bolivia).
- **Negocios ya registrados sin número (o con uno mal escrito)**: `/auth/login` y `/auth/me` devuelven `datos_pendientes: ["ruc"]`.
  - Al administrador del negocio la app lo lleva a **"Actualiza los datos de tu negocio"** (`app/completar-datos.tsx`): elige país e ingresa su RUC/RUT/NIT. No puede salir de ahí sin completarlo (solo cerrar sesión). Se pide una sola vez y va antes que la pantalla de suscripción.
  - Guarda con `PATCH /auth/completar-datos` (mismas validaciones y unicidad; funciona aunque el plan esté vencido; solo administradores; 409 si el negocio ya tiene un número válido).
  - Los empleados no quedan frenados. La cuenta superadmin nunca recibe datos pendientes.
  - Panel "Negocios y pagos" (superadmin): muestra país y número de cada negocio, avisa cuántos no lo tienen y el botón **"Corregir RUC"** lo cambia con `PATCH /suscripcion/admin/negocios/{id}/identificacion`.
  - Las versiones anteriores de la app ignoran `datos_pendientes`: el pedido aparece al instalar esta versión.
- Pruebas: `tests/test_ruc_v2.py` (cada país válido e inválido, país no permitido, único dentro del país, Perú por defecto).

## 1.14 Compras a proveedores y cuentas por pagar — v2.2

Cada compra es ahora el **comprobante** del proveedor (boleta, factura…) con su deuda, sus pagos y sus productos. Multipaís (Perú por defecto, Chile, Bolivia, Colombia).

- **Migración 0018** (idempotente):
  - `proveedores`: RUC/RUT/NIT hasta 20 caracteres (validado con el país), nombre comercial, dirección, correo, vendedor, días de crédito.
  - `movimientos_proveedores`: tipo de comprobante, serie, número, fecha de emisión, moneda y tipo de cambio, contado/crédito, vencimiento, monto pagado, medio de pago, N° de operación, origen y usuario. Índice único `ux_compras_comprobante` (no se registra dos veces el mismo comprobante).
  - `detalles_compra`: líneas "por asociar" (sin producto, no mueven stock), código del proveedor y presentación.
  - Tablas nuevas `aplicaciones_pago` (qué pago cubrió qué compra) y `productos_proveedor` (código del proveedor → producto y último costo).
  - `kardex`: `proveedor_id` y `compra_id`.
  - `configuracion_negocio`: servicio adicional de lectura de documentos (activo, cupo mensual, fecha de solicitud).
  - Datos existentes: compras como crédito sin vencimiento, fecha de emisión = fecha de registro, "F001-123" separado en serie y número, pagos anteriores aplicados FIFO, kárdex y equivalencias completados.
- **Por país** (`app/services/paises.py`): impuesto (IGV 18 % PE, IVA 19 % CL y CO, IVA 13 % BO), moneda local + USD con tipo de cambio, tipos de comprobante (p. ej. guía de despacho en Chile, documento equivalente POS en Colombia) y medios de pago (Yape/Plin, QR, Nequi/Daviplata).
- **API `/compras`** (`compras_service.py`):
  - Registrar compra, ver, anular (solo admin) y asociar una línea pendiente.
  - Pagos a un comprobante elegido o automáticos (vence antes primero), con nota de crédito como medio de pago.
  - Cuentas por pagar con alertas (vencidas y por vencer en 3 días), estado de cuenta por proveedor (JSON y Excel), último costo por proveedor de cada producto.
  - Al contado se genera su pago; al crédito el vencimiento sale de los días de crédito del proveedor.
  - Con líneas reconocidas: sube el stock, recalcula el costo promedio y escribe el kárdex con proveedor y comprobante.
  - Anular: se bloquea si la mercadería ya se vendió o si tiene pagos de otros movimientos; revierte stock y costo promedio.
- **Formas de ingreso** (todas llegan a "Revisar y confirmar"):
  - **Excel** (recomendado): plantilla por país (Comprobantes, Detalle, Pagos e Instrucciones), vista previa con errores por fila y confirmación en lote; subirlo dos veces no duplica.
  - **Formulario** con el aviso "Te recomendamos cargar tus compras desde Excel".
  - **Voz** (usa los minutos del plan).
  - **XML** del comprobante electrónico, gratis: SUNAT/DIAN UBL 2.1, SII DTE y SIAT.
  - **Foto o PDF con IA: servicio adicional fuera del plan.** El administrador lo pide por correo desde la app (le llega a info@hameraidata.com y al panel), el superadmin lo activa con un cupo mensual en "Negocios y pagos → Lectura docs", y cada lectura queda en `consumo_ia` (`documento_compra`).
- **Reconocimiento de productos**: por código del proveedor (se aprende al guardar), código propio o nombre (medidas unidas: "395 GR" = "395g").
- Los endpoints antiguos `/proveedores/{id}/movimientos` (app anterior) usan la misma lógica. El kárdex del producto muestra proveedor y comprobante y se filtra por proveedor. El registro de compras para el contador usa la fecha de emisión y el tipo real del comprobante.
- App:
  - Pantallas: Nueva compra, Detalle de compra, Registrar pago, Compras desde Excel y Cuentas por pagar.
  - La ficha del proveedor muestra sus comprobantes y el botón para descargar el estado de cuenta en Excel.
  - En la lista de proveedores: acceso a cuentas por pagar con número de alertas y atajo para registrar una compra.
  - En el producto: último costo por proveedor.
  - No pide permisos nuevos: las fotos se eligen de la galería.
- Pruebas: `tests/test_compras_v2.py`.

## 1.15 Compras sincronizadas con el inventario y precio de venta controlado — v2.2

Regla: **el costo se actualiza solo; el precio de venta lo pone siempre el administrador; un producto nuevo que entra por una compra no se vende hasta tener precio.**

- **Migración 0019** (idempotente):
  - `productos.precio_pendiente`.
  - Tabla `historial_precios`.
  - `detalles_compra.destino`.
  - `movimientos_proveedores.inventario_estado`.
  - Tres opciones en `configuracion_negocio`.
  - Datos existentes: las compras sin productos de los últimos 30 días quedan PENDIENTE y las más antiguas NO_APLICA. Ningún producto existente se bloquea.
- **Destino de cada línea** (la revisión lo propone; el administrador lo cambia):
  - Mi producto: sube el stock, el costo y el kárdex.
  - Producto nuevo: se crea con nombre, presentación, unidades y costo de la boleta, y queda bloqueado si no se le pone precio. Si ya existe uno con el mismo nombre, se usa ese.
  - Ya lo ingresé: no mueve el stock, así que no se duplica; solo guarda costo, proveedor y equivalencia.
  - No es mercadería: flete, bolsas o servicio; solo cuenta en la deuda.
- **Precio de venta opcional en la revisión.** Muestra el costo por unidad nuevo y el anterior, y el precio actual. Alerta si se vende a pérdida. Cada cambio va al historial (COMPRA, EXCEL o MANUAL).
- **Compras sin productos:** una compra registrada solo con el monto queda PENDIENTE. Se completa con `POST /compras/{id}/lineas`, que exige que los productos sumen el total, o se marca "No lleva productos". Las líneas sin decidir se resuelven con `PATCH /compras/{id}/lineas/{linea}` (los cuatro destinos).
- **Productos sin precio** (`/inventario/precios/...`):
  - Tres grupos: bloqueados; precio 0, que son productos antiguos que se venden pero quedan marcados; y a pérdida.
  - Precio en la app o con un Excel solo de pendientes. El Excel tiene una columna "PRECIO DE VENTA NUEVO", vista previa antes de aplicar, y solo cambia precios.
- **Venta y fiado:** rechazan un producto bloqueado (409) y la app lo muestra con candado.
- **Pendientes** (`GET /compras/pendientes`): compras sin productos, productos sin precio y por revisar, y pagos vencidos o por vencer. Se muestra como tarjeta en Proveedores y como aviso en Inventario.
- **Configuración del administrador** (Panel → Compras, `GET/PUT /compras/configuracion`): alertar si se vende a pérdida, crear productos nuevos automáticamente (bloqueados) o preguntar uno por uno, y pedir el precio al registrar la compra.
- **Permisos:**
  - Todo `/compras`, el historial de proveedores, crear o editar proveedores, el endpoint antiguo de movimientos y la voz de proveedores son solo para el administrador.
  - Los empleados solo ven la lista de proveedores sin montos (`saldo` = null) y sin la ficha.
  - Solo el administrador puede desbloquear un producto con precio pendiente.
- **Anular una compra** que creó un producto: si el producto queda sin stock y sin precio, se desactiva. Las líneas "Ya lo ingresé" no revierten stock.
- **Producto:** muestra el historial de precios, el aviso de bloqueo y el último costo por proveedor.
- Pruebas: `tests/test_compras_inventario_v2.py`.

## 1.16 Ventas: pago dividido, correcciones y anulación con solicitud — v2.2

- **Migración 0020** (idempotente):
  - Tablas `pagos_venta` (cada parte del pago) y `cambios_venta` (historial).
  - Columnas nuevas en `ventas`: `monto_fiado`, `corregida`, datos de la solicitud y de la anulación.
  - Las ventas existentes quedan con un solo pago (FIADO si fueron a crédito). Las "Mixto" antiguas siguen como MIXTO.
- **Pago dividido** (`pagos` en `POST /ventas`, opcional):
  - De 1 a 4 partes con EFECTIVO, YAPE, PLIN, IZIPAY, TARJETA o FIADO, que deben sumar exactamente el total.
  - La parte FIADO exige cliente y le crea la deuda solo por esa parte (**fiado parcial**).
  - La app anterior (`tipo_pago`/`metodo_pago`) sigue funcionando.
  - En la app: un toque para lo normal, "+ Dividir pago" (la última parte se completa sola), vuelto del efectivo y elegir el cliente si hay fiado.
- **Corregir una venta:**
  - `PATCH /ventas/{id}/pago`: cambiar o dividir el pago. Ajusta el fiado del cliente por la diferencia.
  - `PUT /ventas/{id}/productos`: cantidades y productos. El stock se ajusta solo por la diferencia y queda en el kárdex.
  - Empleado: **solo ventas del mismo día** y **sin cambiar precios ni descuentos**. Administrador: siempre.
  - La venta queda marcada "Corregida", con historial (`GET /ventas/{id}/historial`, con el antes y el después). El administrador recibe un aviso en tiempo real.
- **Anular: solo el administrador**, con motivo obligatorio (`POST /ventas/{id}/anular`).
  - `DELETE /ventas/{id}` (app anterior) ahora también exige administrador. Antes el servidor dejaba anular a cualquiera aunque la app ocultara el botón.
  - El empleado **solicita la anulación** (`POST /ventas/{id}/solicitar-anulacion`, con motivo). El administrador recibe el aviso, la ve en Ventas y la aprueba (anula) o la rechaza (`POST /ventas/{id}/rechazar-anulacion`).
- **Reportes:** el desglose por método de pago, el registro de ventas (p. ej. "Efectivo + Yape") y los ingresos de contado usan las partes reales del pago. El fiado parcial cuenta como crédito.
- Pruebas: `tests/test_ventas_correcciones_v2.py`.

## 1.17 Venta por voz rápida, clara y liviana — v2.2

Objetivo: dictar una venta y verla en el carrito en 1–3 s, con menos datos y menos batería.

| # | Cambio | Dónde |
|---|---|---|
| 1 | Espera de 45 s para la voz (antes 15 s: con señal débil se cortaba) | `frontend/src/services/api.ts` (`VOZ_TIMEOUT`) |
| 2 | Grabación 16 kHz mono AAC a 32 kbps (~4 KB/s, antes ~8 KB/s a 44.1 kHz) | `frontend/src/hooks/useGrabadorVoz.ts` |
| 3 | Audio como archivo (`POST /ventas/voz`, multipart), sin base64 (~33% menos datos) | `endpoints/ventas.py`, `api.ts` |
| 4 | La transcripción recibe los nombres de los productos del negocio (los más vendidos de 60 días al final), guardados 5 min por negocio | `services/voz_ventas.py` (`contexto`) |
| 5 | Intérprete por reglas en el servidor ("dos inca kola y medio kilo de arroz"): sin segunda llamada a la IA. La IA de texto solo entra con precios dichos, correcciones ("no, mejor tres"), quitar productos o términos no encontrados | `voz_ventas.py` (`interpretar_reglas`, `procesar`) |
| 6 | Cliente de OpenAI reutilizado entre ventas (conexión abierta; 30 s de espera, 1 reintento) | `voz_service.py` (`get_openai_client`) |
| 7 | Emparejamiento en el servidor: apodo aprendido → código → nombre → palabras (plurales, medidas "1 litro" = "1L", "coca cola" = "Cocacola", parecidos "vitorio" ≈ "vittorio"); los productos sin precio de venta no se ofrecen. Si no se encuentra, la app muestra "¿… es?" con opciones; al elegir (o buscar y elegir) se aprende el apodo (`POST /ventas/voz/aprender`, tabla `alias_productos`) | `voz_ventas.py`, migración `0021` |
| 8 | Mantener presionado para hablar (soltar = enviar) o toque corto; se envía solo tras 1.5 s de silencio o a los 30 s | `NuevaVentaScreen.tsx`, `useGrabadorVoz.ts` |
| 9 | Modelo de transcripción `gpt-transcribe` (si existe en `modelos_ia`); si OpenAI no lo tiene disponible para la clave, se usa `whisper-1` automáticamente | migración `0021`, `voz_service.py` (`transcribir_bytes`) |

- `POST /ventas/voz/interpretar` (base64) sigue funcionando para las apps sin actualizar y usa el mismo flujo; ahora responde también `producto_id`, `confianza`, `candidatos` y `fuente` (`reglas` | `ia`).
- Un texto simple (`texto` sin audio) que las reglas entienden no consume IA ni minutos de voz.
- La migración `0021` cambia `modelo_transcripcion` a `gpt-transcribe` con el trigger de precios de planes desactivado, para no recalcular los precios automáticos.
- **Corrección (mismo día):** mantener para hablar también en fiados, proveedores y compras (`BotonVoz` usa `useGrabadorVoz`); el corte por silencio se mide contra el ruido del local (12 dB sobre el fondo = voz), no con un umbral fijo que en una bodega ruidosa no cortaba nunca.
- **Fiados por voz con precio del inventario:** "1 kilo de arroz" → producto vinculado (descuenta stock / kárdex) y monto = precio de venta × cantidad. Si se dice el precio, se respeta. Al cambiar la cantidad o vincular un producto a mano, el monto se recalcula (si no lo escribió el usuario). `voz_ventas.procesar_fiado`, `POST /clientes/voz/interpretar`, `MovimientoScreen.tsx`.
- Pruebas: `tests/test_voz_ventas_v2.py`.

---

## 1.18 Fiados: autocompletado y revisiones antes de guardar — v2.2

Solo en fiados a clientes (`MovimientoScreen.tsx`, lógica en `src/utils/validarFiado.ts`):

- **Autocompletado:** al escribir el producto se sugieren hasta 5 del inventario (todas las palabras escritas, sin tildes; los que no tienen precio de venta no salen). Al elegir uno se vincula y el monto = precio de venta × cantidad.
- **Al confirmar, tres revisiones en orden** (cada una con «Revisar», que vuelve a la lista sin guardar):
  1. **Precio distinto al inventario** (monto escrito a mano): «Arroz Costeño 1kg está a S/5.00; pusiste S/2.00…». Opciones: usar el precio del inventario o mantener el monto.
  2. **Cantidad inusual** (por voz o teclado): más de 100, decimales en productos por unidad, o más de 3 veces el stock (y 10 o más por encima). Opción: «Sí, son correctas».
  3. **No está en stock:** producto sin stock suficiente o que no está en el inventario. «No, quitarlos» los excluye de la lista; «Sí, continuar» guarda igual (el servidor permite stock negativo).

---

## 1.19 Carga de productos por Excel: el mismo código suma stock — v2.2

- Antes cada fila del Excel creaba un producto nuevo aunque su código ya existiera (y Excel convierte «00001» en 1).
- Ahora `POST /inventario/productos/importar-excel?vista_previa=true` revisa sin guardar: productos nuevos y códigos que ya existen, con el nombre actual, el del Excel y el stock que se sumará. «00001», «1» y 1.0 son el mismo código; mayúsculas y espacios no importan.
- La app muestra «Productos que ya existen»: el stock se suma al mismo producto (kárdex «Carga por Excel»; costo promedio ponderado) y, si el nombre cambia, el administrador elige cuál conservar. Se envía `decisiones` = JSON `{codigo: "actual" | "nuevo"}`; sin decisión se conserva el nombre actual (también para apps antiguas).
- Filas repetidas en el mismo Excel se juntan; stock negativo es error de fila. El precio solo se completa si el producto no tenía.
- Crear un producto a mano con un código que ya existe responde 409 con el nombre del producto.
- **Fusionar duplicados ya ingresados** (`duplicados_service.py`, solo admin): `GET /inventario/duplicados` agrupa productos activos con el mismo código o, sin código, el mismo nombre; `POST /inventario/duplicados/fusionar` deja uno con la suma del stock (costo ponderado, kárdex «Fusión de duplicado»), mueve ventas, fiados, kárdex, compras, historial de precios, apodos y equivalencias de proveedor, y desactiva los demás. En Inventario aparece el aviso «N productos duplicados». Pruebas: `tests/test_duplicados_v2.py`.
- Pruebas: `tests/test_inventario_excel_v2.py`. Se corrigió `tests/test_compras_v2.py`, que usaba la fecha UTC en vez de la de Lima.

---

## 1.20 Cobro de fiados con uno o varios métodos de pago — v2.2

- Migración `0022`: `movimientos_clientes.metodo_pago` (EFECTIVO, YAPE, PLIN, IZIPAY, TARJETA), `referencia` y `grupo_pago` (une las partes de un cobro dividido). Los fiados y los cobros anteriores quedan sin método.
- `POST /clientes/{id}/cobro` con `pagos: [{metodo, monto, referencia?}]` (1 a 4 partes): un PAGO por parte, todo o nada, con bloqueo de fila; la suma no puede pasar de la deuda. «Fiado» no es medio de cobro. `POST /clientes/{id}/movimientos` acepta además `metodo_pago` en un PAGO simple.
- App: en Cobro aparece «¿Cómo pagó?» con el mismo editor de ventas (`EditorPagos` con `sinFiado`): un toque o «Dividir pago». Tras guardar se muestra el QR de Yape o Plin con el monto de esa parte (uno tras otro si hay ambos). El historial del cliente muestra el método.
- Pruebas: `test_cobro_de_fiado_con_pago_dividido`.
- **Pantalla propia «Cobrar deuda»** (`CobroScreen.tsx`, ruta `/clientes/[id]/cobro`): «Debe S/xx» en grande; botón «Todo» o el monto; «Quedará debiendo» en vivo; método con Efectivo ya elegido y «Dividir pago»; QR de Yape/Plin con el monto ANTES de registrar; un solo botón que dice lo que hace («Cobrar S/50.00 en Efectivo»), sin ventana extra. Después: saldo nuevo, constancia por WhatsApp y «Deshacer». La voz queda como opción secundaria. Cobrar toda la deuda en efectivo = 2 toques. La ruta antigua de cobro redirige aquí.

---

## 1.21 Registro manual de compras más simple — v2.2

- **Producto que ya existe:** en cada línea se escribe el nombre y aparecen los productos del inventario al instante. Al elegir uno se llena solo con su **última compra** (de ese proveedor si la hay): presentación, unidades por caja, costo, código del proveedor. Se ve el stock, el precio de venta y el costo actual. Nuevo endpoint `GET /compras/productos/{id}/ultima-compra?proveedor_id=` (`compras_service.ultima_compra_producto`).
- **Producto nuevo:** "Es nuevo: crear «…»" abre un formulario por pasos con ayuda en cada campo (nombre → ¿cómo llegó? → unidades por caja → cuántas llegaron → precio por cada una). El código, la descripción de la boleta y el tipo de línea quedan en "Más detalles".
- **Precio de venta al guardar (siempre):** antes de guardar, `RevisionPrecios` muestra cada producto con el costo nuevo, el anterior, el precio actual y la ganancia. Opciones: **Conservar** o **Cambiar** (con un precio sugerido que mantiene el margen y botones ±0.10). El precio elegido viaja en `precio_venta` de la línea y `aplicar_precio` lo pone en el producto con su historial, así que se usa desde ya en ventas y fiados.
- **Voz:** "Dictar productos" **agrega** líneas a lo ya escrito, sin borrar nada. Envía el `proveedor_id` y el prompt pone primero los productos que más se le compran a ese proveedor. Hay reglas de dictado (cajas ×24, precio por caja o total, kilos), y si falta el precio no se inventa. Lo que no se dijo (unidades por caja, código, precio) se completa con la última compra y se avisa. Si no se reconoce el producto, se usa el mismo emparejamiento de la voz de ventas.
- Pruebas: `tests/test_compras_registro_v2.py`.
- **Código del proveedor automático:** al elegir el producto se pone el código que usa ese proveedor (de su última compra); si nunca se le compró, el código del producto. Ya no se copia el código de otro proveedor.
- **Fechas con calendario** (`components/common/SelectorFecha`, sin dependencias nativas): fecha de emisión (hasta hoy), vencimiento de la compra (opcional, atajos +7/+15/+30 días), fecha del pago a proveedor y vencimiento del producto. Ya no se escriben a mano.


## 1.22 Anular compras pagadas y comprobante único por proveedor — v2.2

- **Anular con todo a la vista** (`AnularCompraModal`, `GET /compras/{id}/anulacion`): muestra el stock que sale, la deuda que se cancela y lo que ya se pagó. Si la compra estaba pagada (al contado o con abonos), se elige qué pasa con ese dinero:
  - **El proveedor lo devuelve** (`DELETE /compras/{id}?reembolso=DEVUELTO`, por defecto): el pago se revierte por ese monto y queda la nota «Reembolso S/x por anulación de B001-5». La app avisa «El proveedor debe devolverte S/x».
  - **Descontarlo de lo que le debo** (`reembolso=DESCONTAR`): se aplica por FIFO a sus otras compras pendientes. Lo que no alcance a descontarse, lo devuelve el proveedor.
  - Antes, una compra con abonos no se podía anular sin borrar esos pagos uno por uno. Si era al contado, el pago desaparecía sin decir cuánto había que recuperar.
  - `DELETE` ahora responde 200 con `{deuda_anulada, reembolso, descontado}`. También se usa al eliminar una compra desde el perfil del proveedor.
- **Un proveedor no repite la serie-número**, aunque cambie el tipo (boleta/factura/otro) o se escriba con ceros delante. Sin serie, no se repite el número.
  - Validación en `comprobante_existente`.
  - Índices únicos en la migración **0023**. Si en la base ya hubiera repetidos, el índice no se crea y la app igual lo valida.
  - Aviso en vivo al escribir la serie y el número (`GET /compras/comprobante-existe`).
  - Una compra anulada libera su número.
- Pruebas: `test_anular_compra_pagada_dice_cuanto_devuelve_o_descuenta_y_comprobante_unico`.

## 1.23 Ayuda en cada pantalla (ícono ⓘ) — v2.2

- `components/common/Ayuda`: un ícono pequeño (!) dentro de un círculo, junto al título. Al tocarlo explica en 2 a 5 puntos cómo se usa esa parte y se cierra con «Entendido».
- Todos los textos están en `src/ayuda/contenido.ts`, uno por clave. Para corregir un texto se edita solo ese archivo.
- Está en 26 pantallas: inicio, ventas, clientes, fiados, cobro, inventario, producto, kárdex, ajuste, precios pendientes, proveedores, compras, pagos, cuentas por pagar, reportes, reportes para el contador y suscripción.
- Hay ayuda propia en las secciones que más la necesitan: «Pago» de la venta y «Productos» de la compra.
- **Responsive:** el título y el ícono comparten la fila. El título se achica o pasa a 2 líneas y nunca empuja el ícono fuera de la pantalla. La ventana de ayuda tiene ancho máximo y se desplaza si el texto es largo.
- **Se nota que existe:** mientras no se haya abierto en esa pantalla, se ve como una pastilla «Ayuda» que late suavemente. Al abrirla una vez queda solo el ícono (se guarda en AsyncStorage `ayuda_vistas_v1`). En Inicio sale una vez el aviso «¿Dudas? En cada pantalla… toca Ayuda».

## 1.24 Reportes: «No se pudo cargar» en Resultados y días en hora de Lima — v2.2

- **Causa:** la tendencia de 6 meses agrupaba con `date_trunc('month', …)`. Con asyncpg, el `'month'` iba como parámetro distinto en el SELECT y en el GROUP BY, y Postgres respondía `GroupingError` (500). Por eso la pestaña Resultados mostraba siempre «No se pudo cargar» y su PDF/Excel tampoco salía.
- **Corrección:** se usa `literal_column("'month'")`.
- **Hora de Perú:** Lambda corre en UTC. De 7 p. m. a medianoche, «Hoy» y las ventas de esas horas caían en el día siguiente.
  - Ahora los períodos usan la fecha y la hora de Lima (`_hoy()`, fechas con `tzinfo=America/Lima`).
  - Se agrupa por día y por mes en hora de Lima (`_local()`).
  - «Generado el…» de los PDF también va en hora de Lima.
- Prueba: `tests/test_reportes_dashboard_v2.py` (los 4 dashboards × 3 períodos, PDF/Excel y una venta de las 9 p. m. que debe contar hoy).

## 1.25 Solo para Perú — v2.2

- **Registro y RUC:**
  - Se quitó el selector de país (registro, «Completar datos» y el panel de negocios del superadmin).
  - Solo se acepta RUC de SUNAT: 11 dígitos y teclado numérico.
  - Otro país responde 422 «Por ahora CaseritoAI solo está disponible en Perú».
- **Backend:**
  - `identidad_fiscal` y `paises` solo tienen Perú: IGV 18 %, PEN (y USD con tipo de cambio para compras), comprobantes de SUNAT, Yape/Plin.
  - Se quitaron los validadores RUT/NIT y la lectura de XML de Chile (DTE), Bolivia (SIAT) y Colombia (DIAN). Solo se lee UBL 2.1 de SUNAT.
  - `pais_negocio` siempre es PE.
- **Negocios antiguos de otro país (si hubiera):** quedan con «datos pendientes». La app les pide su RUC y, al guardarlo, pasan a PE.
- Se movió `SelectorPais.tsx` a `_to_delete/`.
- Pruebas: `test_solo_peru`, `test_registro_de_otro_pais_se_rechaza_y_ruc_unico` y `test_solo_peru_soles_dolares_igv_y_comprobantes_sunat`.

## 1.26 Prueba gratuita: 7 días, voz con tope y +7 días de premio — v2.2

- **Migración 0024:**
  - `configuracion_sistema.trial_days` = 7.
  - Columnas nuevas: `trial_minutos_voz` (60; 0 = ilimitada), `trial_bonus_dias` (7; 0 = sin premio), `trial_bonus_ventas` (20) y `trial_bonus_productos` (10).
  - `suscripciones.trial_bonus_aplicado`.
  - Las pruebas en curso con menos de 7 días pasan a 7.
- **Voz en la prueba:** tiene tope de minutos. Al agotarse responde 402 `VOZ_AGOTADA` («Usaste los 60 minutos de voz de la prueba gratuita»), y se sigue registrando a mano.
- **Premio:** si durante la prueba el negocio tiene ≥10 productos y ≥20 ventas, suma 7 días, una sola vez (`planes_service.revisar_prueba`).
  - Se revisa en todos los puntos donde se decide si la prueba venció: middleware, `/auth/me`, `/suscripcion/estado` y `/limite`, y el job diario. Si lo cumple justo el último día, no se bloquea.
  - Al darlo se reinician los avisos para la nueva fecha de fin.
- **Avisos por correo** (`enviar_recordatorio_prueba`): 2 días antes y el último día. Si aún puede ganar el premio, dice qué le falta.
- `/suscripcion/estado` agrega `trial_fin`, `premio` y `voz_prueba`.
- Los 5 valores se editan sin desplegar desde `PATCH /sistema/ia` (superadmin) o directo en Neon. Aplican a los nuevos registros; la voz y el premio aplican a todos los que están en prueba.
- **App:**
  - `PremioPrueba` en Inicio y en Suscripción: días que quedan, minutos de voz y barras «Carga tu inventario x/10» y «Registra ventas x/20».
  - El banner de suscripción aparece solo en los últimos 2 días.
  - Se quitó el contador «Operaciones hoy x/999999».
- Pruebas: `test_prueba_gratuita_voz_con_tope…`, `test_premio_de_7_dias_por_usar_la_app_una_sola_vez` y `test_sin_usar_la_app_la_prueba_termina_y_avisos_por_correo`.

## 1.27 Avisos completos y responsive; Soporte sin notas DIAG — v2.2

- **Toasts** (`src/utils/toastConfig.tsx`, se instala en `_layout`): antes cortaban el texto en 1 línea. Ahora:
  - El título usa hasta 3 líneas y el detalle hasta 6.
  - El ancho es el 92 % de la pantalla (máximo 520) y el alto crece con el texto.
  - El tiempo en pantalla va de 3.5 a 9 s según lo largo, y se cierran al tocarlos. Aplica a los 186 avisos de la app sin tocar cada pantalla.
- **Recuperar contraseña:** respeta la barra de estado y el borde inferior (SafeAreaView), y el texto pasa a «Revisa tu correo… mira en Spam o Promociones».
- **Soporte → Registros de error:** las notas `DIAG/*` que guardaron versiones anteriores ya no se muestran y se borran del celular. Solo quedan errores reales.
- **Ventanas:** diálogos de compra y venta, hoja de importación de inventario, QR del cobro y anular compra.
  - Tienen ancho máximo y alto máximo según la pantalla.
  - El QR se adapta al ancho.

## 1.28 Panel del superadmin «Negocios y pagos» completo — v2.2

- **Buscador** por nombre, RUC, correo, nombre del administrador, celular o dirección (sin importar tildes). Filtros: Todos, Solicitudes, En prueba, Activos y Vencidos.
- **Resumen arriba:** negocios por estado; costo de IA del mes (total y con la clave global), minutos de voz y tokens; uso de la app en 30 días; negocios activos en los últimos 7 días.
- **Por negocio:**
  - RUC, fecha de alta, administrador con su correo y número de usuarios.
  - Contacto con un toque: WhatsApp, correo y «Ubicar» (Google Maps con la dirección, o búsqueda por nombre si no tiene).
  - **Solicitudes:** plan pedido (nombre, precio y dispositivos) y lectura de documentos con su mensaje, cada una con «Responder a <correo>».
  - **Plan contratado:** precio, duración, dispositivos, minutos de voz, vigencia y último pago. En prueba: días restantes, fecha de fin y si ganó el premio.
  - **Uso:** última actividad, minutos en la app y días activos (30 días), ventas del mes, y voz con IA del mes (minutos, usos y costo).
  - **«Más detalle»:** clave de IA que usa (ahora dice «Global de CaseritoAI (tuya)» o «Propia del negocio»), tokens de entrada y salida, costo con tu clave, costo histórico, dispositivos y lectura de documentos.
- **Backend:**
  - `GET /suscripcion/admin/negocios` con consultas agrupadas (ya no una por negocio) y `resumen`.
  - Se guarda quién pidió el plan o el servicio, con su mensaje (migración **0025**).
  - **Tiempo de uso:** tabla `actividad_diaria` (minutos por usuario y día, hora de Lima), anotada en `get_current_usuario` como máximo 1 vez por minuto (`services/actividad.py`). Es una estimación desde este despliegue. Entra en la purga de cuenta.
- Prueba: `tests/test_panel_superadmin_v2.py`.
- **Corrección del despliegue:** el deploy del backend se detuvo porque fallaron 2 pruebas en CI. El script `infra/sql/limpiar_negocios_cliente.sql` no incluía la tabla nueva `actividad_diaria`, y la prueba del panel suponía días de prueba mayores a 0. Por eso la app nueva mostraba el panel sin los datos nuevos (correo, última actividad, ventas, voz). Corregido: 179 pruebas en verde corriendo la suite completa como en CI.

## 1.29 Panel del superadmin: última actividad, tiempo de uso y costo de IA reales — v2.2

- **Última actividad:** es lo más reciente entre el uso medido, el **último inicio de sesión** (`sesiones_usuario`, con historia de antes) y la **última venta**. Se muestra con fecha y hora.
  - Nueva fila «Último inicio de sesión».
  - El uso también se anota para el superadmin.
  - Si falla al anotar, queda en CloudWatch como error.
- **Tiempo en la app:** si todavía no hay datos, dice «Aún sin datos (se mide desde …)» en lugar de «0 min».
- **IA:** sección visible, no escondida en «Más detalle»:
  - Voz del mes.
  - Tokens del mes con su total (entrada + salida).
  - Costo del mes y la parte con tu clave.
  - **Costo total desde el inicio**. El histórico incluye también los tokens totales.
- **Costo en 0:** si el modelo no tenía precio en `modelos_ia`, el costo se guardaba en 0.
  - Ahora se usa un precio de respaldo (`voz_service.costo_estimado`): transcripción 0.006 USD/min (0.003 los modelos «mini»), texto 0.15 y 0.60 USD por millón de tokens.
  - La migración **0026** recalcula los consumos antiguos guardados en 0.

## 1.30 Sin pagos dentro de la app (política de pagos de Google Play) — v2.3

- **Suscripción** solo muestra el estado:
  - Plan, fechas, días de prueba, minutos de voz y el premio de la prueba.
  - Ya no hay precios, planes a la venta, formulario de Culqi ni «Solicitar activación».
  - Nuevo «Actualizar estado»: trae el plan activado en el servidor y, si estaba bloqueado, desbloquea la app.
  - Nuevo «Ayuda con mi cuenta» (WhatsApp de soporte, sin enlace de pago).
- `CulqiCheckout.tsx` sale de la app: el cobro se hará fuera de ella (correo, WhatsApp, página web).
  - Los endpoints `/suscripcion/pagar` y `/solicitar-contacto` siguen en el backend, sin cambios.
- **Textos sin invitar a pagar:**
  - Banner de la prueba: «Toca para ver el estado de tu cuenta».
  - Voz agotada: botón «Ver mi plan».
  - Mensajes 402 del servidor: «Tu plan no está activo. Tus datos siguen guardados…».
  - Ayuda de Suscripción.
  - Términos en Acerca de: sin precios viejos ni mención del procesador de pagos.
- La activación manual del plan desde el panel del superadmin sigue igual.

## 1.31 Pago del plan fuera de la app: enlace seguro + página /pagar + webhook de Culqi — v2.3

- **Enlace de pago** (`enlaces_pago`, migración **0027**):
  - El token aleatorio solo viaja en el enlace; en la BD se guarda su SHA-256.
  - Vence en 72 h (`HORAS_ENLACE_PAGO`), sirve para un solo pago y solo para el plan de ese negocio.
  - Incluido en `ORDEN_PURGA` y en `limpiar_negocios_cliente.sql`.
- **Endpoints públicos** (`/api/v1/pagos`, sin bloqueo):
  - `GET /enlace/{token}`: nombre del negocio, correo enmascarado, estado y planes con la clave pública.
  - `POST /enlace/{token}/cobrar`: monto del servidor, 3D Secure, activa el plan y marca el enlace como usado.
  - `POST /webhook/culqi`: del aviso solo toma el id del cargo, lo consulta a Culqi con cada clave secreta activa, verifica monto y moneda, y activa una sola vez por cargo. Opcional: `?k=` con `CULQI_WEBHOOK_TOKEN`.
- **Cobro y activación** pasan a `services/cobro_culqi.py`, compartidos con `/suscripcion/pagar` (mismo comportamiento, mismas pruebas).
- **Panel del superadmin:**
  - Botón «Enviar enlace de pago»: abre WhatsApp con el mensaje y el enlace listos.
  - Endpoint `POST /suscripcion/admin/negocios/{id}/enlace-pago`.
- **Correos:** recordatorios de prueba y de vencimiento y aviso de plan vencido llevan el botón con el enlace de pago. Ya no dicen «desde la app». Si no se pudo crear el enlace, dan el WhatsApp de soporte.
- **Autoservicio:** `POST /pagos/solicitar-enlace` con el correo del administrador.
  - El enlace llega solo a ese correo (`enviar_enlace_pago`).
  - Responde siempre lo mismo, exista o no la cuenta.
  - Máximo 3 enlaces por hora por negocio.
- **Landing** (repo `web-caseritoai`):
  - Nueva página `/pagar` con el formulario oficial de Culqi y 3D Secure.
  - Se eliminó la ruta `/api/checkout` (no corría en GitHub Pages y cobraba el monto enviado por el navegador).
  - `/pagar` sin enlace: el cliente escribe su correo y recibe su enlace.
  - `/pagar` con enlace: pasos «Elige tu plan → Paga → Listo», resumen con «Activo hasta» y total, y botón fijo en el celular.
  - Enlace vencido o usado: pide uno nuevo ahí mismo.
  - Botón «Pagar mi plan» en el menú y bajo los precios.
  - Planes (nombre, celulares, minutos de voz, precio, descripción, «Más elegido») leídos de la BD (`lib/planes.ts`).
  - `/checkout` muestra «Empieza en 3 pasos».
  - La prueba gratis dice 7 días en todo el sitio (antes decía 14).
  - Términos y reembolsos sin «renovación automática».

## 1.32 CORS: la landing no podía llamar a la API — v2.3

- **Causa:** en Lambda, el header `Access-Control-Allow-Origin` salía dos veces: `*` de FastAPI y el origen de la Function URL. El navegador bloqueaba toda llamada desde `caserito.hameraidata.com` («Failed to fetch» / «NetworkError»).
  - Por eso la web mostraba los precios de respaldo y no los de la BD.
  - La app móvil no usa CORS, por eso nunca falló.
- **Arreglo:** en Lambda, el CORS lo pone solo la Function URL; FastAPI lo agrega únicamente fuera de Lambda (local o docker). Prueba nueva.
- **Culqi3DS:** el script avisa por `postMessage` también al generar la huella del dispositivo. La página tomaba esos avisos como un error del pago («Falta configurar el objeto 'settings'»).
  - Ahora configura `Culqi3DS.settings` antes de `generateDevice()`.
  - Solo escucha esos mensajes mientras el banco está validando.
  - Usa el correo del administrador (nuevo campo `email_cobro` del enlace), que Culqi exige válido; también lo prellena en el formulario.
- **Landing:** un error de red muestra «No pudimos conectar» con un botón «Reintentar», en lugar de «Este enlace ya no sirve» o el texto técnico. Los precios de respaldo ahora coinciden con los de la BD.

## 1.33 Seguridad del pago web — v2.3

1. **El código del enlace no se filtra.**
   - `/pagar` lo saca de la barra de direcciones al cargar (`history.replaceState`) y lo guarda solo en la pestaña (`sessionStorage`), por si recarga.
   - Toda la web envía a terceros solo el dominio como página de origen (`referrer: strict-origin-when-cross-origin`).
2. **Tiempo de respuesta constante:** `POST /pagos/solicitar-enlace` tarda siempre al menos 2 s (`TIEMPO_MINIMO_RESPUESTA`), exista o no la cuenta. Así no se puede deducir qué correos están registrados.
3. **Sin cobros dobles:** un cobro en curso bloquea el enlace por 3 minutos (`cobro_en_curso_hasta` y `cobro_culqi_token`, migración **0028**).
   - Otra pestaña recibe un 409.
   - El reintento con 3D Secure usa el mismo token de Culqi y sí pasa.
   - Un rechazo del banco libera el enlace.
4. **Webhook con clave obligatoria** (`?k=`):
   - Es `CULQI_WEBHOOK_TOKEN` si está definida; si no, se deriva de `SECRET_KEY`.
   - El superadmin ve la URL completa en «Planes, Culqi e IA» → Culqi (`GET /sistema/webhook-culqi`).
5. **Clave secreta de Culqi cifrada en la BD** (`cuentas_culqi.secret_key`, Fernet; `app/core/cifrado.py`):
   - La clave de cifrado es `CIFRADO_SECRETOS_KEY` o, si no está, se deriva de `SECRET_KEY`.
   - El código lee la clave en claro (`SecretoCifrado`). Los valores antiguos en texto plano se siguen leyendo y el job diario los cifra (`cifrar_pendientes`).
   - ⚠ Si cambia `SECRET_KEY`, hay que volver a pegar la clave secreta en el panel.
6. **Todos los secretos de la BD cifrados** (`COLUMNAS_SECRETAS`): `cuentas_culqi.secret_key`, `configuracion_sistema.culqi_secret_key`, `configuracion_sistema.openai_api_key` y `configuracion_negocio.openai_api_key`.
   - La migración **0029** amplía esas columnas a `varchar(600)`, porque el texto cifrado de una clave de OpenAI no cabía en 200.
   - El job diario cifra lo que aún esté en texto plano, incluido lo pegado a mano por SQL.
   - ⚠ **Incidente del deploy:** cambiar el tipo de una columna invalida las sentencias preparadas que guarda el pooler de Neon (PgBouncer). El seed falló con «cached statement plan is invalid» y la API respondía error en las consultas a esas tablas.
     - **Solución:** reiniciar el compute de Neon (cierra las conexiones del pooler) y volver a correr el deploy.
     - El seed ahora reintenta.
     - **Regla:** evitar `ALTER COLUMN ... TYPE` en tablas usadas en cada petición; si hace falta, reiniciar el compute de Neon después de migrar.

## 1.34 Los botones del celular ya no tapan el menú — v2.3

- **Causa:** desde Expo SDK 54 / RN 0.81, Android dibuja la app de borde a borde. Los botones del celular (atrás · inicio · recientes) o la barra de gestos quedaban encima del menú de abajo y de los botones finales de cada pantalla.
- **Raíz (`app/_layout.tsx`):** un `SafeAreaView` con `edges={['bottom']}` envuelve todas las pantallas y deja libre solo la franja que tapa la barra del sistema (0 si no hay barra).
  - Las pantallas que ya tenían su propio `SafeAreaView` no suman margen doble, porque mide lo que de verdad se superpone.
- **Modales a pantalla completa:** nuevo `components/common/Modal.tsx` (mismo uso que el de react-native) que envuelve el contenido en un `SafeAreaView` arriba y abajo. Se usa en admin, negocios, proveedor, detalle de venta, contactos, selectores de producto y proveedor, editor de pagos y perfil del cliente.
- **Hojas que suben desde abajo** (Planes, Culqi e IA; revisión de inventario) y aviso de actualización: margen inferior con `useSafeAreaInsets`.

## 1.35 Menú de abajo con 4 pestañas y panel de administración con aire — v2.3

- **Menú de abajo:** Inicio · Ventas · Fiados · Stock (antes 6 pestañas, muy cargado).
  - Compras y Reportes siguen en las tarjetas de Inicio (`href: null`).
  - La tarjeta Reportes la ve solo el administrador, como antes la pestaña.
- **Inicio, resumen de deudas:**
  - «Debes a proveedores» lo ve solo el administrador. El empleado ve solo «Te deben tus clientes», en una tarjeta a lo ancho.
  - Arreglado «S/NaN»: el backend manda `saldo = null` de proveedores a los empleados y se sumaba como NaN.
  - Diseño más suave: tarjetas blancas con borde fino, ícono en un círculo de color tenue y monto en gris oscuro. Al tocar una tarjeta se abre Fiados o Compras.
- **Panel de administración:** las 5 secciones (Usuarios, Dispositivos, Diseño, Cobro QR, Compras) eran píldoras apretadas y con el texto cortado. Ahora se desplazan a lo ancho, con espacio entre ellas, texto completo e ícono más grande.

## 1.36 R8: código del release optimizado y ofuscado — v2.3

- **Aviso de Play Console** «La optimización de código DEX está por debajo de nuestro umbral» (ofuscación 1 %, plazo feb 2027).
  - Se activan `android.enableMinifyInReleaseBuilds` y `android.enableShrinkResourcesInReleaseBuilds` en `android/gradle.properties`.
  - También en `expo-build-properties` de `app.json`, por si se regenera la carpeta android.
- **`proguard-rules.pro`:**
  - Conserva los métodos que React Native llama por reflexión (`@ReactMethod`, `@ReactProp`).
  - Conserva el módulo nativo propio `com.caseritoai.app.*`.
- El `.aab` incluye el archivo de mapeo: los errores en Android vitals se ven con nombres reales.
- ⚠ **Probar el build en prueba interna antes de pasarlo a la prueba cerrada:** R8 puede romper librerías que usan reflexión.
## 2. Pipeline backend (`.github/workflows/deploy-caseritoai.yml`)

| # | Cambio | Por qué |
|---|---|---|
| P1 | Nuevo job **`tests`** (Python 3.12 + pytest) antes de construir. | Antes los tests nunca corrían. Si fallan, no se toca producción. |
| P2 | `concurrency: deploy-backend-prod` (sin cancelar el que está en curso). | Dos pushes seguidos ya no migran ni despliegan en paralelo. |
| P3 | **Pre-chequeo de variables de las Lambdas**: `SECRET_KEY` presente, de ≥ 32 caracteres e **idéntica** en api/ws (se compara por hash, sin imprimir valores); `DATABASE_URL` y `CRON_SECRET` presentes; `DEBUG` distinto de `true`. | Falla **antes** de migrar, con un mensaje que dice exactamente qué falta. |
| P4 | Se guarda la imagen que estaba corriendo antes del deploy. | Es la base del rollback. |
| P5 | Las migraciones y el seed reciben una `SECRET_KEY` efímera (`openssl rand`). | La config v2 la exige. Esos pasos no firman tokens. |
| P6 | **Smoke test** a la Function URL `/health` (6 intentos): exige HTTP 200 y la versión de la imagen nueva. | Antes nadie verificaba que el deploy funcionara. |
| P7 | Verificación del dominio público, **informativa** (no hace rollback). | Si falla el dominio pero la Function URL responde, el problema es DNS o CloudFront (como en el incidente del 20-sep), no el código. |
| P8 | **Rollback automático** de las dos Lambdas a la imagen anterior si algo falla después de empezar a actualizarlas. | Deja de quedar producción a medias. ⚠️ Las migraciones **no** se revierten (ver regla abajo). |

**Regla nueva para migraciones:** como el rollback no revierte la base de datos, toda migración tiene que ser **compatible hacia atrás**: agregar columnas nullable o tablas nuevas, sí; borrar o renombrar en el mismo deploy que el código que deja de usarlas, no.

**IAM:** `infra/aws/caseritoai-ci-policy.json` y `backend/iam-policy-github-actions.json` ahora son **idénticas** (antes no coincidían y no estaba claro cuál estaba aplicada). Quedan en mínimo privilegio: se quita `UpdateFunctionConfiguration`, que no se usaba.

## 3. Frontend / Android

| # | Archivo | Cambio | Por qué |
|---|---|---|---|
| F1 | `frontend/src/services/api.ts` | La IP local `192.168.18.25` solo se usa con `__DEV__`. Un build release sin `EXPO_PUBLIC_API_URL` apunta a `https://caseritoai.hameraidata.com`. | Antes, un release compilado sin la variable intentaba conectarse por HTTP a tu laptop. |
| F2 | `app.json`, `AndroidManifest.xml` | Se elimina `WRITE_CONTACTS` (bloqueado con `tools:node="remove"`). | La app solo **lee** contactos (`getContactsAsync`). Un permiso sensible menos para la revisión de Play. |
| F3 | `app.json` | `version` sube de `1.1.0` a **`2.0.0`**. | Versión 2 de la app. El `versionCode` lo sigue calculando el workflow (100 + nº de corrida). |
| F4 | `deploy-frontend-build.yml` | Los paths ahora incluyen `app/**`, `src/**`, `assets/**`, `babel.config.js` y `patches/**`. Se corrige el comentario que mencionaba un `deploy-frontend-ota.yml` inexistente. | Antes los cambios de pantallas nunca generaban build, así que los fixes no llegaban a los usuarios. |
| F5 | `deploy-frontend-build.yml` | Nuevo paso **"Validar secrets de firma"**. | `build.gradle` firmaba con `debug.keystore` sin avisar si faltaba la keystore de release. |
| F6 | `deploy-frontend-build.yml` | `EXPO_PUBLIC_WS_URL` cae al endpoint de producción si no existe la Variable, y se registra en el log a qué API y WS apunta el build. | Antes el `.aab` podía salir sin tiempo real sin que nadie se enterara. |
| F7 | `deploy-frontend-build.yml` | `concurrency` con `cancel-in-progress`. | Solo se compila el último push (ahorra unos 15 minutos de runner por push repetido). |

**Verificación:** `tsc --noEmit` pasa sin errores.

## 3.1 Cumplimiento de Google Play y migración a Expo SDK 54 — app v2.1.0

Objetivo: que la app no vuelva a quedar observada por Play. Cada cambio responde a una política concreta.

| # | Archivo | Cambio | Política / motivo |
|---|---|---|---|
| P1 | `package.json` | **Expo SDK 51 → 54** (RN 0.81.5, React 19.1, expo-router 6, React Navigation 7, TypeScript 5.9). | **Target API 36** obligatorio para subir actualizaciones desde el 31-ago-2026. SDK 54 compila con `compileSdk/targetSdk 36` y NDK r27, que alinea las librerías a **16 KB** (exigido desde el 1-feb-2027). |
| P2 | `app.json` | Plugin `expo-build-properties` fija `compileSdkVersion/targetSdkVersion 36` y `buildTools 36.0.0`. | El target queda explícito en el repo y no depende del valor por defecto del SDK. |
| P3 | `app.json`, manifest | Se quita `READ_MEDIA_IMAGES` y se bloquean `READ_EXTERNAL_STORAGE`, `SYSTEM_ALERT_WINDOW` y `CAMERA`. El logo y los QR se eligen con el **selector de fotos del sistema** (no pide permiso). | **Política de fotos y videos:** apps sin uso central de la galería no pueden pedir `READ_MEDIA_IMAGES`. |
| P4 | `app.json` | `expo-image-picker` con `photosPermission:false, cameraPermission:false`. Ya **no** se usa `microphonePermission:false`. | Ese flag habría bloqueado `RECORD_AUDIO` en toda la app y roto la voz. |
| P5 | `app/eliminar-cuenta.tsx`, `acerca.tsx`, `LoginScreen.tsx` | Pantalla "Eliminar mi cuenta" (contraseña + escribir ELIMINAR), enlace a la política web y "Recuperar mi cuenta". | **Política de eliminación de cuentas**: debe poder hacerse dentro de la app. |
| P6 | `plugins/withCaseritoaiAndroid.js` + `plugins/android-src/*.kt` | **Config plugin**: vuelve a aplicar en cada `expo prebuild` el módulo nativo `RecreateActivity`, el `versionCode/versionName` por `-P` y la firma de release por variables de entorno. | Antes eran ediciones a mano en `android/` que se perdían al regenerar. Ahora la próxima migración de SDK es `npx expo prebuild -p android --clean`. |
| P7 | `patches/expo-modules-core+3.0.30.patch` | Se recrea para la versión nueva el parche de null-safety (`requestedPermissions?.contains(...) == true`). El de 1.12.26 se retira. | El bug sigue sin corregirse upstream en 3.0.30 (verificado en el código fuente). |
| P8 | 5 archivos con `expo-file-system` | El import pasa a `'expo-file-system/legacy'`. | En SDK 54 la API clásica se movió a `/legacy`. |
| P9 | `app/admin.tsx` | `MediaTypeOptions.Images` → `['images']`. | API obsoleta en image-picker 17. |
| P10 | `android/` | Se regenera con el template de SDK 54: íconos `.webp`, `splashscreen_logo`, Gradle 8.14.3, AGP 8.11 y `edgeToEdgeEnabled=true`. | El template viejo de SDK 51 no compila con API 36. |
| P11 | `deploy-frontend-build.yml` | Node 22, `platforms;android-36`, `build-tools;36.0.0` y `ndk;27.1.12297006`. | Las versiones que pide RN 0.81. |
| P12 | `app.json` | `newArchEnabled: false`. | SDK 54 es el **último** que permite la arquitectura antigua. Se mantiene para no mezclar dos migraciones; la Nueva Arquitectura queda pendiente para SDK 55. |

**Retirado por no usarse (0 imports en el código):** `react-native-reanimated` (y su plugin de babel), `react-native-paper`, `react-native-vector-icons` (ya incluido en `@expo/vector-icons`), `@react-navigation/bottom-tabs`, `@react-navigation/native-stack` y `expo-status-bar`. Menos peso en el `.aab` y menos librerías nativas que auditar.

**Verificación (local):** `tsc --noEmit` da 0 errores; `expo prebuild --clean` aplica el plugin (RecreateActivity registrado, versión y firma presentes, `targetSdk 36`); `expo export --platform android` genera el bundle Hermes de 5,8 MB sin errores. **Falta:** compilar el `.aab` en GitHub Actions y probarlo en un teléfono físico vía Internal testing.

**A tener en cuenta:** con edge-to-edge, el contenido llega debajo de la barra de estado. Todas las pantallas usan `SafeAreaView` de `react-native-safe-area-context`, que lo maneja, pero conviene revisarlo visualmente. `expo-av` está *deprecated* en SDK 54 (funciona, pero se elimina en SDK 55): migrar la grabación de voz a `expo-audio` antes del próximo SDK.

## 4. Cron de suscripciones (`cron-suscripciones.yml`)

| # | Cambio | Por qué |
|---|---|---|
| C1 | Valida que existan `API_URL` y `CRON_SECRET`, y hace 3 reintentos de 60 s (sin reintentar ante 401/503, que son errores de configuración). | Cubre el cold start de Lambda y la autosuspensión de Neon. |
| C2 | Nuevo job **`keepalive`**: vuelve a habilitar el workflow vía la API de GitHub en cada corrida. | **El repo es público**: GitHub desactiva los crons tras 60 días sin actividad. Es una mitigación. La solución definitiva es EventBridge (ver Pendientes). |
| C3 | Comentarios corregidos (ya no mencionan Cloud Run). | — |

## 5. Documentación

- **[v2.1] Retirados** (movidos a `_to_delete/`, ignorado por git): `infra/prod/` (plan Hetzner), `infra/aws/arquitectura.md` y `ecs-task-definition.json` (plan ECS/RDS), `frontend/%ProgramData%/` (basura de Windows) y el parche de `expo-modules-core` 1.12.26.
- **[v2.1] Seguridad:** `infra/docker/docker-compose.yml` ya no contiene el `NGROK_AUTHTOKEN`; lo lee del entorno. **Hay que rotar el token viejo**, porque quedó en el historial público.
- `PLAY_CONSOLE.md`: guía paso a paso del formulario de Play (seguridad de datos, URLs, contactos, testers).
- `README_DEPLOY.md` §14.2: se agrega el paso **[v2]** para configurar `SECRET_KEY` en `caseritoai-ws`.
- `DIAGNOSTICO_DEPLOY.md`: se elimina la sugerencia de forzar deploys con `echo >> backend/main.py`.

---

## 6. Pendientes (no incluidos en v2.0.0, en orden de prioridad)

1. ✅ ~~Migrar a Expo SDK 54~~: hecho en 3.1. Queda **probar el `.aab` en un teléfono físico** (Internal testing) antes de promoverlo. Para SDK 55: Nueva Arquitectura y `expo-av` → `expo-audio`.
2. 🟠 **OIDC en lugar de access keys** (`aws-actions/configure-aws-credentials` con `role-to-assume`). Requiere crear un proveedor OIDC y un rol en IAM. Después se borran las keys `AWS_ACCESS_KEY_ID`/`SECRET`.
3. 🟠 **Cron en AWS EventBridge Scheduler** apuntando a `/api/v1/cron/revisar-suscripciones` (gratis y no depende de la actividad del repo).
4. 🟡 Branch o backup de Neon antes de cada migración.
5. 🟡 Proteger la Function URL detrás de CloudFront (OAC + `AuthType AWS_IAM`) y restringir CORS.
6. 🟡 DNS en Hostinger: borrar `A api → 18.204.164.70` y `A backend → 54.174.82.130` (restos sin uso, riesgo de *subdomain takeover*).
7. ✅ ~~Limpieza~~: hecha en 3.1 y §5 (`SYSTEM_ALERT_WINDOW` está bloqueado). Opcional: mover los `.md` sueltos a `docs/`.
8. 🟡 OTA con EAS Update (o documentar que no se usará).
9. Play Console: verificación de desarrollador (vencía el 30-sep-2026) y prueba cerrada con 12 testers durante 14 días.
10. 🟡 Siguientes usos de Redis: estado de la suscripción por negocio (hoy se consulta en cada request), límite diario de operaciones y *rate limiting* de la voz.
11. 🟡 **Imágenes a S3 + CloudFront:** mover `logo_base64`, `yape_qr_base64` y `plin_qr_base64` de Postgres a S3, servidos con una URL con hash, cachés de 1 año y OAC. Aligera la respuesta de personalización, la base de datos y la memoria de la app.
