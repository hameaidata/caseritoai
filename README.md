# CaseritoAI

Sistema de gestión para bodegas, tiendas y mercados peruanos: ventas, fiados (crédito informal a clientes), compras a proveedores e inventario — todo registrable **por voz**, pensado para un dueño de negocio que atiende todo el día y no tiene tiempo de tipear.

Desarrollado por **[Hamer AI & Data](https://hameraidata.com/)** ([LinkedIn](https://www.linkedin.com/company/hamer-ai-data)).

---

## 1. Descripción general

CaseritoAI resuelve un problema muy específico de la bodega peruana: la mayoría vive del fiado (crédito informal al vecino) y no lleva ningún registro más allá de un cuaderno. La app permite hablarle al celular — "arroz dos kilos cinco soles, azúcar un kilo tres soles" — y que quede registrado como venta o como fiado, sin necesidad de escanear código de barras ni llenar formularios.

A diferencia de los sistemas POS tradicionales (que giran en torno a facturación electrónica SUNAT y código de barras), CaseritoAI gira en torno a **voz + crédito informal**, que es el dolor más cotidiano del segmento. No requiere tener el inventario cargado para poder vender — el inventario es una capa opcional que, cuando está cargada, se descuenta automáticamente tanto en ventas como en fiados.

**Segmentos de negocio objetivo:**
- **Bodega/tienda familiar** (1 dispositivo) — el mercado núcleo, operado por una sola familia.
- **Local** (3–5 dispositivos) — negocios con un equipo pequeño.
- **Empresa** (10+ dispositivos) — mercados o cadenas con varios puestos/cajas.

---

## 2. Arquitectura de producción

CaseritoAI corre en producción sobre AWS con un modelo **pago por uso** (nada corre, nada se cobra, hasta que llega tráfico real) — no sobre contenedores siempre encendidos.

```
                    push a main
                        │
                        ▼
              ┌──────────────────┐
              │  GitHub Actions   │  build imagen → push a ECR →
              │  (CI/CD)          │  migraciones → deploy Lambda
              └─────────┬─────────┘
                        │
                        ▼
              ┌──────────────────┐
              │  Amazon ECR       │  repo: caseritoai-api
              └─────────┬─────────┘
                        │
                        ▼
   ┌──────────────────────────┐        ┌──────────────────┐
   │  AWS Lambda               │───────▶│  Neon (Postgres)  │
   │  caseritoai-api            │        │  externo, pago    │
   │  + Function URL (HTTPS)    │        │  por cómputo activo│
   └───────────┬────────────────┘        └──────────────────┘
               │                          ┌──────────────────┐
               ├─────────────────────────▶│  Upstash (Redis)  │
               │                          │  externo, pago     │
               │                          │  por comando        │
               │                          └──────────────────┘
               │
               │   (segunda función Lambda, misma imagen)
               ▼
   ┌──────────────────────────┐        ┌──────────────────────┐
   │  AWS Lambda caseritoai-ws  │◀──────▶│  API Gateway          │
   │  (connect/disconnect)      │        │  WebSocket             │
   └───────────┬────────────────┘        └──────────────────────┘
               ▼
   ┌──────────────────────────┐
   │  DynamoDB                  │  tabla caseritoai-ws-connections
   │  caseritoai-ws-connections  │  (connection_id → negocio_id)
   └──────────────────────────┘

         CloudFront + ACM  →  caseritoai.hameraidata.com
         (dominio propio delante de la Function URL)

              GitHub Actions (cron diario, 9am Perú)
                    │
                    ▼
      POST /api/v1/cron/revisar-suscripciones (Function URL)
```

**Por qué esta combinación:** Lambda + Function URL escala a cero de verdad (sin capacidad mínima corriendo, a diferencia de ECS/App Runner/EC2); Neon (Postgres) y Upstash (Redis) quedan fuera de AWS, como servicios externos que también escalan a cero — si el backend se cae, los datos ni se enteran. El detalle completo de cómo levantar/eliminar cada pieza está en [`README_DEPLOY.md`](./README_DEPLOY.md), y los comandos del día a día (logs, relanzar, verificar estado) están en [`OPERACIONES.md`](./OPERACIONES.md).

**Dominio propio:** `caseritoai.hameraidata.com` (subdominio de `hameraidata.com`, la web de la empresa) apunta, vía CloudFront, a la Function URL de Lambda.

**Tiempo real (WebSocket):** un fiado, un pago o una venta registrada en un dispositivo aparece sola (sin pull-to-refresh) en cualquier otro dispositivo logueado al mismo negocio. Si algún día se desarma esta infraestructura, la app sigue funcionando igual — cada pantalla también refresca al volver a tener foco, y `notificar_negocio()` es un no-op en cuanto `WS_MANAGEMENT_ENDPOINT` queda vacío.

**Multi-tenant por `negocio_id`:** cada tabla operativa (ventas, movimientos de cliente/proveedor, productos, kardex) tiene una columna `negocio_id`, y cada consulta la filtra explícitamente — un negocio nunca puede ver datos de otro. Las métricas agregadas de todos los negocios (`/suscripcion/admin/stats`) están restringidas a `es_superadmin`.

**Autenticación:** JWT con sesiones registradas en base de datos (`sesiones_usuario`), lo que permite limitar cuántos dispositivos pueden estar conectados simultáneamente por negocio (según el plan contratado) y expulsar sesiones individuales desde el panel admin.

**Job de fondo:** `scheduler_service.py` puede correr como tarea interna del proceso (`ENABLE_INTERNAL_SCHEDULER=true`, solo tiene sentido en un servidor siempre encendido) o, como corre hoy en producción sobre Lambda, ser disparado externamente por el cron de GitHub Actions (`cron-suscripciones.yml`) contra `POST /api/v1/cron/revisar-suscripciones` — necesario porque una función Lambda no puede "quedarse corriendo" esperando la medianoche.

> **Nota sobre rutas de infraestructura alternativas presentes en el repo, no usadas en producción:** `infra/aws/arquitectura.md` describe un plan anterior sobre ECS Fargate + RDS + ElastiCache, e `infra/prod/` (Caddy + Docker Compose + Hetzner) describe un plan alternativo de VPS de bajo costo. Ninguno de los dos es el que está desplegado hoy — la arquitectura real y vigente es la de Lambda descrita arriba y en `README_DEPLOY.md`. Se dejan en el repo como referencia histórica/alternativa, no como documentación activa.

---

## 3. Stack tecnológico

| Capa | Tecnología |
|---|---|
| App móvil | React Native + Expo (bare workflow), Expo Router (navegación por archivos) |
| Estado global | Zustand |
| Formularios | react-hook-form + zod |
| Backend | FastAPI (Python 3.12), SQLAlchemy 2.0 async, Mangum (adaptador ASGI → Lambda) |
| Cómputo | AWS Lambda (contenedor Docker) + Function URL, detrás de CloudFront para el dominio propio |
| Base de datos | Neon (PostgreSQL 16 serverless, autosuspende en reposo) |
| Cache/sesiones | Upstash (Redis serverless, TLS) |
| Tiempo real | API Gateway WebSocket + Lambda `caseritoai-ws` + tabla DynamoDB `caseritoai-ws-connections` |
| Migraciones | Alembic |
| IA de voz | OpenAI Whisper (transcripción) + GPT-4o / GPT-4o-mini (extracción de datos) |
| Pagos | Culqi (Checkout Custom vía WebView + API de Cargos) |
| Email | Resend (o SMTP como respaldo) |
| Reportes | ReportLab (PDF) + openpyxl (Excel), con secciones de gráficos y análisis financiero (ver §5.6) |
| CI/CD | GitHub Actions — build/push a ECR, migraciones, deploy Lambda, build nativo de Android, cron diario |
| Build Android | Gradle directo en GitHub Actions (sin EAS Build) + submit automático a Play Store (Internal testing) |
| Contenedores (solo desarrollo local) | Docker Compose — corre únicamente la API + un túnel ngrok; se conecta a un branch de Neon/Upstash de desarrollo, no a Postgres/Redis locales |

---

## 4. Estructura del proyecto

```
caseritoai/
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/
│   │   │   ├── auth.py         # registro, login, sesiones, recuperación de contraseña
│   │   │   ├── ventas.py       # caja rápida (contado/crédito), voz
│   │   │   ├── clientes.py     # fiados: CRUD, movimientos, voz, PDF
│   │   │   ├── proveedores.py  # compras/pagos a proveedor, voz
│   │   │   ├── inventario.py   # productos, categorías, kardex, alertas, ajustes, import/export Excel
│   │   │   ├── suscripcion.py  # planes, pago con Culqi, estado, límites
│   │   │   ├── negocio.py      # personalización (logo/colores/QR), config técnica
│   │   │   ├── admin.py        # usuarios y sesiones del negocio (solo admin)
│   │   │   ├── reportes.py     # PDF/Excel generales (incluye análisis CxC vs CxP)
│   │   │   └── cron.py         # endpoint interno para el cron de vencimientos
│   │   ├── models/             # ORM (SQLAlchemy) — un archivo por dominio
│   │   ├── schemas/             # Pydantic (request/response)
│   │   ├── services/
│   │   │   ├── voz_service.py             # Whisper + GPT (fiados/proveedores)
│   │   │   ├── email_service.py           # Resend/SMTP — recuperación + avisos de vencimiento
│   │   │   ├── scheduler_service.py       # job de vencimientos de suscripción
│   │   │   ├── reporte_service.py         # generación de PDF/Excel (ventas/fiados/compras + CxC vs CxP)
│   │   │   ├── inventario_excel_service.py # plantilla + carga masiva de productos por Excel
│   │   │   └── realtime_service.py        # empuja eventos a dispositivos conectados (WebSocket)
│   │   ├── websocket_handler.py  # handler $connect/$disconnect de la función Lambda caseritoai-ws
│   │   ├── middleware/suscripcion.py  # verificar_limite_operacion (trial/plan) + bloquear_si_suscripcion_vencida (bloqueo total del router cuando el plan está vencido/cancelado)
│   │   └── main.py              # arranque, lifespan, seed, scheduler
│   ├── Dockerfile.lambda        # imagen usada por ambas funciones Lambda (api y ws)
│   └── alembic/versions/        # migraciones
├── frontend/
│   ├── app/                     # rutas (Expo Router)
│   │   ├── (tabs)/               # Dashboard, Ventas, Clientes, Proveedores, Inventario, Reportes
│   │   ├── login.tsx, register.tsx, recuperar-password.tsx
│   │   ├── admin.tsx             # panel admin (personalización, usuarios, config técnica)
│   │   ├── suscripcion.tsx       # también es la pantalla de bloqueo cuando el plan vence
│   │   └── acerca.tsx            # info de la app + Hamer AI & Data
│   ├── src/
│   │   ├── screens/              # pantallas por módulo
│   │   ├── components/common/    # Button, Card, Input, BotonVoz, CulqiCheckout, LoadingScreen...
│   │   ├── services/
│   │   │   ├── api.ts             # cliente axios + todos los endpoints tipados
│   │   │   └── realtime.ts        # cliente WebSocket (conecta al loguearse, reconecta solo)
│   │   ├── store/
│   │   │   ├── authStore.ts       # sesión, personalización y estado de suscripción (Zustand)
│   │   │   └── realtimeStore.ts   # estado de conexión WebSocket
│   │   ├── utils/matchProducto.ts # emparejamiento difuso de productos para voz
│   │   └── theme/                # sistema de diseño (colores, tipografía, espaciado)
│   ├── android/                  # proyecto nativo (bare workflow) — se compila con Gradle en CI
│   └── assets/                   # ícono, splash, adaptive-icon, notification-icon
├── infra/
│   ├── aws/                      # policies/config JSON para el despliegue Lambda real (ver README_DEPLOY.md)
│   ├── docker/docker-compose.yml # solo desarrollo local
│   └── prod/                     # plan alternativo (Hetzner/Caddy), NO usado en producción — ver nota §2
├── .github/workflows/
│   ├── deploy-caseritoai.yml       # build+deploy backend (Lambda api + ws) en cada push a main
│   ├── deploy-frontend-build.yml   # build nativo Android (Gradle) + submit a Play Store
│   ├── frontend-ci.yml             # typecheck en cada push/PR de frontend
│   └── cron-suscripciones.yml      # cron diario de vencimientos
├── README_DEPLOY.md              # guía paso a paso de la infraestructura AWS (crear/eliminar cada recurso)
├── README_DEPLOY_FRONTEND.md      # guía del pipeline de build/submit de Android
└── OPERACIONES.md                # comandos de soporte: logs, estado, relanzamientos, rollback
```

---

## 5. Módulos y funcionalidades

### 5.1 Autenticación y sesiones
- Registro crea el negocio, el usuario admin y una suscripción en **trial** (14 días, 10 operaciones/día por defecto — configurable).
- Login por email/contraseña → JWT. Cada sesión se registra en `sesiones_usuario` (dispositivo, IP, fecha) y el número de sesiones simultáneas está limitado por el plan del negocio; al superarlo, se expulsa la sesión más antigua.
- Recuperación de contraseña: código de 6 dígitos por email, válido 15 minutos, un solo uso, cierra todas las sesiones al confirmarse.
- **El login nunca se bloquea por plan vencido** (ver §5.7) — la app decide qué mostrar según `suscripcion_estado` en la respuesta de `/auth/login` y `/auth/me`.

### 5.2 Ventas (caja rápida)
- Contado únicamente (crédito se maneja desde el módulo de Fiados). Búsqueda de producto manual o por voz.
- Por voz: graba → Whisper transcribe → GPT-4o-mini extrae productos y cantidades → se emparejan contra el inventario con un algoritmo difuso (tolera acentos, mayúsculas, coincidencias parciales) que corre en el dispositivo, sin ida y vuelta al servidor por cada producto.
- **No depende de tener stock cargado**: si el producto existe en inventario, se descuenta stock (puede quedar en negativo); si no existe, la venta se registra igual con una línea libre.
- Métodos de pago: efectivo, Yape, Plin, Izipay, tarjeta, mixto. Al elegir Yape o Plin, se muestra automáticamente el QR de cobro del negocio (subido desde el panel admin).
- Otros dispositivos del mismo negocio ven la venta nueva sin recargar (WebSocket, ver §2).

### 5.3 Fiados (Clientes)
- Registro de deuda por voz: uno o varios ítems en una sola grabación ("le fié aceite diez soles y azúcar cinco"), usando GPT-4o para mayor precisión en montos.
- Cada ítem se puede vincular opcionalmente a un producto real del inventario (con cantidad editable) — si se vincula, el fiado descuenta stock automáticamente, igual que una venta al contado. Si no se vincula, el fiado se guarda igual (nunca bloquea el registro).
- Botón de cobro con QR de Yape/Plin al registrar un pago recibido.
- Reporte PDF del historial de un cliente.
- Importar cliente desde la agenda de contactos del teléfono.

### 5.4 Proveedores
- Registro de compras y pagos, también por voz. Las compras con productos vinculados actualizan el stock y el costo promedio ponderado, con conversión automática de unidad de compra → unidad de venta (ej. 1 caja = 12 unidades).

### 5.5 Inventario
- Productos con unidad de venta y unidad de compra independientes, precio, costo promedio, stock mínimo, fecha de vencimiento.
- Kardex completo: cada movimiento de stock (venta, fiado, compra, ajuste manual, devolución) queda registrado con motivo y saldo resultante.
- Alertas de stock bajo y de productos por vencer.
- Ajuste manual de stock, y una acción rápida de "regularizar a cero" cuando el stock queda en negativo (por ventas/fiados registrados antes de cargar el inventario).
- Carga masiva de productos por plantilla Excel (`inventario_excel_service.py`).

### 5.6 Reportes — PDF y Excel
- Reporte general de ventas/fiados/compras por período (hoy, semana, mes), en PDF (ReportLab) o Excel (openpyxl), con diseño profesional: portada con datos del negocio, tarjetas de KPI, tablas con estilo consistente, numeración de página, y gráficos nativos (barras) en ambos formatos.
- **Análisis financiero CxC vs CxP** (cuentas por cobrar — lo que deben los clientes — vs. cuentas por pagar — lo que se debe a proveedores): incluye gráfico comparativo de barras, posición neta de capital de trabajo comercial (CxC − CxP), ratio de cobertura (CxC / CxP) e interpretación en lenguaje llano de si la posición es favorable o no. Pensado como un plus de "informe contable", no solo un listado de movimientos.

### 5.7 Suscripciones y pagos (Culqi)
- 4 planes por cantidad de dispositivos — **Bodega Familiar** (1), **Local** (3 o 5), **Empresa** (10) — precios configurables desde la base de datos.
- Pago con tarjeta vía **Culqi Checkout Custom**, cargado en un WebView dentro de la app: los datos de tarjeta nunca tocan el backend ni el código de la app, solo se recibe un token de un solo uso que se envía al servidor para generar el cargo. El monto se calcula siempre en el servidor (nunca se confía en un monto enviado por el cliente).
- **Ciclo de vida:** cada pago activa el plan por **exactamente 30 días** desde la fecha de pago. No hay cobro recurrente automático todavía — renovar requiere que el dueño vuelva a pagar desde la app (o por WhatsApp si ya no puede entrar). Un job diario (`cron-suscripciones.yml` → `scheduler_service.py`):
  - Envía un correo de aviso **2 días antes** del vencimiento.
  - Envía un correo de aviso **1 día antes**.
  - El día que vence, pasa el estado a `VENCIDA`.
- **Plan vencido/cancelado — comportamiento actual:** el login **siempre** funciona y **ningún dato se elimina**. Lo que se bloquea es toda la funcionalidad del negocio (clientes, proveedores, reportes, inventario, ventas, configuración) a nivel de router completo en el backend (`bloquear_si_suscripcion_vencida`, ver `backend/app/middleware/suscripcion.py` y `backend/app/api/v1/router.py`), y en el frontend el `AuthGuard` (`frontend/app/_layout.tsx`) redirige y encierra al usuario en la pantalla de suscripción hasta que renueve. El único camino que le queda a un negocio vencido es `suscripcion.router` (ver planes, pagar, cancelar, solicitar contacto). `es_superadmin` está exento de este bloqueo en ambos lados.
- Trial: 14 días con límite de operaciones diarias; plan pago: operaciones ilimitadas (ver §8 sobre el costo real de esto).

### 5.8 Panel de administración
- Personalización visual (logo, colores, QR de Yape/Plin).
- Configuración técnica (clave OpenAI propia del negocio — opcional, si no se configura se usa la clave del sistema).
- Gestión de usuarios/empleados del negocio y sus permisos de admin.
- Ver y cerrar sesiones activas por dispositivo.
- Estadísticas globales de la plataforma (solo para `es_superadmin`).

### 5.9 Voz e Inteligencia Artificial
Cada operación de voz sigue el mismo patrón: **Whisper transcribe → GPT extrae una estructura JSON → el usuario confirma antes de guardar** (nada se guarda automáticamente sin revisión). Ventas usa GPT-4o-mini (más económico, extracción de producto+cantidad); Fiados/Proveedores usa GPT-4o (mayor precisión en montos). Ver §8 para el análisis de costo por operación.

### 5.10 Tiempo real (WebSocket)
Un fiado, pago, venta, cliente o proveedor nuevo registrado en un dispositivo aparece solo (sin pull-to-refresh) en cualquier otro dispositivo logueado al mismo negocio. Ver arquitectura en §2 y despliegue en `README_DEPLOY.md` §14.

---

## 6. Modelo de datos (tablas principales)

| Tabla | Propósito |
|---|---|
| `negocios`, `usuarios` | Negocio (tenant) y sus usuarios/empleados |
| `configuracion_negocio` | Personalización, clave OpenAI propia, límite de dispositivos |
| `configuracion_sistema` | Fila singleton: claves globales (Culqi, OpenAI), precios de planes, parámetros de trial |
| `sesiones_usuario` | Sesiones activas por dispositivo (para el límite de dispositivos simultáneos) |
| `tokens_recuperacion` | Códigos de recuperación de contraseña |
| `clientes`, `movimientos_clientes` | Clientes y su historial de fiados/pagos (con vínculo opcional a producto) |
| `proveedores`, `movimientos_proveedores`, `detalles_compra` | Proveedores, sus compras/pagos y líneas de producto |
| `productos`, `categorias`, `kardex` | Inventario y su historial de movimientos de stock |
| `ventas`, `detalles_venta` | Ventas y sus líneas |
| `suscripciones`, `pagos_suscripcion`, `operaciones_diarias` | Estado del plan, historial de pagos, contador de uso en trial |

Fuera de Postgres: la tabla DynamoDB `caseritoai-ws-connections` (conexiones activas de WebSocket, `connection_id` → `negocio_id`) y la caché de Redis/Upstash (sesiones, rate limiting).

---

## 7. API — endpoints principales

Prefijo base: `/api/v1`

| Recurso | Endpoints clave |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `GET /auth/sesiones`, `POST /auth/recuperar-password` |
| Ventas | `GET/POST /ventas`, `POST /ventas/voz/interpretar` |
| Clientes | `GET/POST /clientes`, `POST /clientes/{id}/movimientos`, `POST /clientes/voz/interpretar`, `GET /clientes/{id}/reporte-pdf` |
| Proveedores | `GET/POST /proveedores`, `POST /proveedores/{id}/movimientos`, `POST /proveedores/voz/interpretar` |
| Inventario | `GET/POST /inventario/productos`, `POST /inventario/productos/{id}/ajuste`, `GET /inventario/productos/{id}/kardex`, `GET /inventario/alertas` |
| Suscripción | `GET /suscripcion/planes`, `GET /suscripcion/estado`, `POST /suscripcion/pagar`, `POST /suscripcion/cancelar` |
| Negocio | `GET/PATCH /negocio/personalizacion`, `GET/PATCH /negocio/configuracion` |
| Admin | `GET/POST /admin/usuarios`, `GET /admin/sesiones` |
| Reportes | `GET /reportes/general?periodo=&formato=` (incluye la sección CxC vs CxP) |
| Cron | `POST /cron/revisar-suscripciones` (solo con header `X-Cron-Secret`, sin sesión de usuario) |

Todos los recursos salvo Auth, Suscripción y Cron se bloquean por completo (`403`) cuando el plan del negocio está `VENCIDA`/`CANCELADA` — ver §5.7.

Documentación interactiva disponible en `/docs` cuando `DEBUG=true`.

---

## 8. Costos de IA y modelo de precios

Cada operación de voz cuesta dinero real (Whisper + GPT). Con precios de OpenAI vigentes: Whisper ≈ US$0.006/min, GPT-4o-mini ≈ US$0.15/US$0.60 por millón de tokens (entrada/salida), GPT-4o ≈ US$2.50/US$10.00. A volúmenes reales de bodega (300–500 ventas/día por dispositivo), el costo de IA por dispositivo puede superar ampliamente lo que cobra el plan más barato si el uso de voz es intensivo — por eso los planes actuales están calibrados con margen, pero **siguen siendo de uso ilimitado sin un tope real todavía**. El siguiente paso recomendado (no implementado aún) es un modelo híbrido de cuota incluida + paquetes adicionales medidos, y ofrecer clave OpenAI propia con descuento para las cuentas más pesadas.

El costo de la infraestructura (Lambda, Neon, Upstash, DynamoDB, CloudFront) está desglosado en `README_DEPLOY.md` §12 — en resumen, prácticamente $0 en reposo y centavos con tráfico real a este volumen de piloto.

---

## 9. Seguridad

- Contraseñas con hash (bcrypt), nunca en texto plano.
- JWT + registro de sesiones en base de datos, con expulsión del dispositivo más antiguo al superar el límite del plan.
- Aislamiento estricto por `negocio_id` en cada consulta — sin excepciones.
- Pagos: los datos de tarjeta nunca tocan el backend ni el JS de la app (Culqi Checkout Custom en WebView); la clave secreta de Culqi vive solo en el servidor; el monto de cada cargo se calcula en el servidor, nunca se confía en el del cliente.
- Recuperación de contraseña sin enumeración de usuarios (mismo mensaje genérico exista o no la cuenta).
- Los códigos de recuperación se almacenan hasheados (SHA-256), nunca en claro.
- Secretos de infraestructura (`.env`, `infra/aws/caseritoai-lambda-env.json`, `infra/aws/caseritoai-ws-*-policy.json`, keystores `.jks`) están en `.gitignore` — nunca se commitean; solo sus `.example` con placeholders se versionan.

> **Punto a corregir (no bloqueante, detectado durante esta revisión):** `infra/docker/docker-compose.yml` tiene un `NGROK_AUTHTOKEN` real escrito en texto plano en el repo (para el túnel de desarrollo). Como es un token de una cuenta personal de ngrok y no de la infraestructura de producción, el impacto es acotado, pero igual conviene rotarlo (ngrok dashboard → Auth → regenerar) y moverlo a una variable de entorno local no versionada.

---

## 10. Variables de entorno (backend)

En producción (Lambda) estas variables viven en `infra/aws/caseritoai-lambda-env.json` (nunca commiteado — copiar desde `.example`) y se aplican con el comando del paso 7 de `README_DEPLOY.md`. En desarrollo local viven en `backend/.env` (copiar desde `backend/.env.example`).

| Variable | Uso |
|---|---|
| `DEBUG` | `true` habilita `/docs` y `create_all()` de tablas nuevas; `false` en producción |
| `DATABASE_URL` | Conexión a Neon — **pooled** (host con `-pooler`), formato `postgresql+asyncpg://...?ssl=require` |
| `REDIS_URL` | Conexión a Upstash — `rediss://` (TLS), no `redis://` |
| `SECRET_KEY` | Firma de JWT — generar con `secrets.token_urlsafe(32)` |
| `ENABLE_INTERNAL_SCHEDULER` | `false` en producción (el cron lo dispara GitHub Actions vía HTTP); `true` solo en un servidor siempre encendido |
| `CRON_SECRET` | Header `X-Cron-Secret` que exige `POST /cron/revisar-suscripciones` — mismo valor que el secret `CRON_SECRET` de GitHub Actions |
| `OPENAI_API_KEY` | Clave global de respaldo para voz (si el negocio no configuró la suya) |
| `CULQI_PUBLIC_KEY` / `CULQI_SECRET_KEY` | Credenciales de Culqi (también configurables desde `configuracion_sistema` en BD) |
| `RESEND_API_KEY` | Envío de emails (recuperación de contraseña, avisos de vencimiento) |
| `WS_MANAGEMENT_ENDPOINT` | Endpoint HTTPS de la API Gateway WebSocket, para que `realtime_service.py` empuje eventos — vacío = tiempo real desactivado, sin romper nada |
| `TRIAL_DAYS` / `TRIAL_OPERATIONS_PER_DAY` | Parámetros del período de prueba |
| `AWS_S3_BUCKET` | Reservado — **no usado hoy**, los reportes se generan al vuelo y se devuelven directo en la respuesta HTTP, no se guardan en S3 |

---

## 11. Desarrollo local

El backend de desarrollo **no** levanta Postgres ni Redis locales — se conecta directo a un branch/base separada de **desarrollo** en Neon y Upstash (nunca a la de producción).

```bash
# Backend (conecta a Neon/Upstash de desarrollo vía backend/.env)
cd infra/docker
docker compose up -d
docker compose exec api alembic upgrade head   # aplicar migraciones

# Frontend
cd frontend
npm install
npx expo start
```

Cambios nativos (permisos, íconos, nuevas dependencias nativas) requieren:

```bash
npx expo prebuild --clean
npx expo run:android
```

Para desplegar a producción o hacer soporte/operaciones sobre lo ya desplegado, ver `README_DEPLOY.md` y `OPERACIONES.md` — este README solo cubre desarrollo.

---

## 12. Migraciones de base de datos

El proyecto usa Alembic (`backend/alembic/versions/`). **Importante:** el backend también corre `Base.metadata.create_all()` en modo `DEBUG` al arrancar, lo que crea tablas nuevas pero nunca altera columnas de tablas existentes — cualquier campo nuevo agregado a un modelo sin su migración correspondiente queda "invisible" para la base de datos real hasta que se escribe y aplica la migración. Esto ya causó varios bugs de producción durante el desarrollo (columnas inexistentes); se recomienda eventualmente desactivar `create_all` y depender 100% de Alembic.

En producción, las migraciones corren automáticamente en cada deploy (`deploy-caseritoai.yml`, paso "Migraciones Alembic contra Neon") — no hace falta correrlas a mano salvo para debug puntual (ver `OPERACIONES.md`).

---

## 13. Limitaciones conocidas

- **Solo Android** — ver [`LIMITANTES_ANDROID.md`](./LIMITANTES_ANDROID.md) para el detalle completo (sin modo offline, fragmentación de fabricantes, dependencia de WhatsApp instalado, etc.). La limitante más crítica ahí señalada es la ausencia de modo offline.
- **Sin facturación electrónica SUNAT** — la app no emite boletas/facturas electrónicas; solo lleva registro interno.
- **Sin cobro recurrente automático** — el pago de suscripción es manual cada 30 días, no hay auto-charge de la tarjeta guardada.
- **Sin autenticación 3D Secure** en el flujo de pago — algunos bancos podrían exigirla para aprobar el cargo.
- **Planes de uso ilimitado sin tope real** — riesgo de costo de IA no cubierto en cuentas muy intensivas (ver §8).
- Yape/PagoEfectivo como método de pago de la suscripción (vs. tarjeta) no está implementado, solo se acepta tarjeta.
- **EAS Update (OTA)** fue retirado del pipeline (commit `c16bc97`) — todo cambio, incluso de solo JS, se distribuye hoy vía build nativo + Play Store (`deploy-frontend-build.yml`), no vía actualización OTA instantánea.

---

## 14. Empresa desarrolladora

**Hamer AI & Data** — consultoría de ingeniería de datos, arquitectura de datos, LLM/RAG y automatización de procesos, Lima, Perú.
Sitio web: [hameraidata.com](https://hameraidata.com/) · [LinkedIn](https://www.linkedin.com/company/hamer-ai-data)
