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

## 2. Arquitectura

```
┌─────────────────────┐        HTTPS/JSON        ┌──────────────────────────┐
│   App Android        │ ────────────────────────▶│   Backend FastAPI         │
│   (Expo / React      │◀──────────────────────── │   (Python 3.12, async)    │
│    Native)            │                          │                          │
└──────────┬───────────┘                          └───────────┬──────────────┘
           │                                                   │
           │ WebView (Culqi Checkout)                          │
           ▼                                                   ▼
   ┌───────────────┐                              ┌─────────────────────────┐
   │  Culqi (pagos) │                              │  PostgreSQL 16            │
   └───────────────┘                              │  (multi-tenant por        │
                                                    │   negocio_id)             │
                                                    └─────────────────────────┘
                                                                 │
                                          ┌──────────────────────┼──────────────────────┐
                                          ▼                      ▼                      ▼
                                   ┌─────────────┐      ┌─────────────┐        ┌──────────────┐
                                   │  OpenAI      │      │   Redis      │        │  Resend/SMTP  │
                                   │  Whisper +   │      │  (sesiones/  │        │  (emails)     │
                                   │  GPT-4o(-mini)│      │   cache)     │        │               │
                                   └─────────────┘      └─────────────┘        └──────────────┘
```

**Multi-tenant por `negocio_id`:** cada tabla operativa (ventas, movimientos de cliente/proveedor, productos, kardex) tiene una columna `negocio_id`, y cada consulta la filtra explícitamente — un negocio nunca puede ver datos de otro. Las únicas métricas agregadas de todos los negocios (`/suscripcion/admin/stats`) están restringidas a usuarios con `es_admin=True` a nivel de plataforma.

**Autenticación:** JWT con sesiones registradas en base de datos (`sesiones_usuario`), lo que permite limitar cuántos dispositivos pueden estar conectados simultáneamente por negocio (según el plan contratado) y expulsar sesiones individuales desde el panel admin.

**Job de fondo:** el backend corre, dentro del mismo proceso de la API (sin worker/Celery separado), un scheduler diario (`scheduler_service.py`) que revisa vencimientos de suscripción y envía avisos por email.

---

## 3. Stack tecnológico

| Capa | Tecnología |
|---|---|
| App móvil | React Native + Expo SDK 51, Expo Router (navegación por archivos) |
| Estado global | Zustand |
| Formularios | react-hook-form + zod |
| Backend | FastAPI (Python 3.12), SQLAlchemy 2.0 async |
| Base de datos | PostgreSQL 16 |
| Cache/sesiones | Redis 7 |
| Migraciones | Alembic |
| IA de voz | OpenAI Whisper (transcripción) + GPT-4o / GPT-4o-mini (extracción de datos) |
| Pagos | Culqi (Checkout Custom vía WebView + API de Cargos) |
| Email | Resend (o SMTP como respaldo) |
| Reportes | ReportLab (PDF) + openpyxl (Excel) |
| Contenedores | Docker Compose (db, redis, api, túnel ngrok para desarrollo) |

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
│   │   │   ├── inventario.py   # productos, categorías, kardex, alertas, ajustes
│   │   │   ├── suscripcion.py  # planes, pago con Culqi, estado, límites
│   │   │   ├── negocio.py      # personalización (logo/colores/QR), config técnica
│   │   │   ├── admin.py        # usuarios y sesiones del negocio (solo admin)
│   │   │   └── reportes.py     # PDF/Excel generales
│   │   ├── models/             # ORM (SQLAlchemy) — un archivo por dominio
│   │   ├── schemas/             # Pydantic (request/response)
│   │   ├── services/
│   │   │   ├── voz_service.py       # Whisper + GPT (fiados/proveedores)
│   │   │   ├── email_service.py     # Resend/SMTP — recuperación + avisos de vencimiento
│   │   │   ├── scheduler_service.py # job diario de vencimientos de suscripción
│   │   │   └── reporte_service.py   # generación de PDF/Excel
│   │   ├── middleware/suscripcion.py  # verificar_limite_operacion (bloqueo por trial/plan)
│   │   └── main.py              # arranque, lifespan, seed, scheduler
│   └── alembic/versions/        # migraciones (0001 → 0005 + 2 autogeneradas vacías)
├── frontend/
│   ├── app/                     # rutas (Expo Router)
│   │   ├── (tabs)/               # Dashboard, Ventas, Clientes, Proveedores, Inventario, Reportes
│   │   ├── login.tsx, register.tsx, recuperar-password.tsx
│   │   ├── admin.tsx             # panel admin (personalización, usuarios, config técnica)
│   │   ├── suscripcion.tsx
│   │   └── acerca.tsx            # info de la app + Hamer AI & Data
│   ├── src/
│   │   ├── screens/              # pantallas por módulo
│   │   ├── components/common/    # Button, Card, Input, BotonVoz, CulqiCheckout, LoadingScreen...
│   │   ├── services/api.ts       # cliente axios + todos los endpoints tipados
│   │   ├── store/authStore.ts    # sesión + personalización (Zustand)
│   │   ├── utils/matchProducto.ts # emparejamiento difuso de productos para voz
│   │   └── theme/                # sistema de diseño (colores, tipografía, espaciado)
│   └── assets/                   # ícono, splash, adaptive-icon, notification-icon
└── infra/docker/docker-compose.yml
```

---

## 5. Módulos y funcionalidades

### 5.1 Autenticación y sesiones
- Registro crea el negocio, el usuario admin y una suscripción en **trial** (14 días, 10 operaciones/día por defecto — configurable).
- Login por email/contraseña → JWT. Cada sesión se registra en `sesiones_usuario` (dispositivo, IP, fecha) y el número de sesiones simultáneas está limitado por el plan del negocio; al superarlo, se expulsa la sesión más antigua.
- Recuperación de contraseña: código de 6 dígitos por email, válido 15 minutos, un solo uso, cierra todas las sesiones al confirmarse.
- El login se bloquea automáticamente si la suscripción está vencida o cancelada (ver §5.7).

### 5.2 Ventas (caja rápida)
- Contado únicamente (crédito se maneja desde el módulo de Fiados). Búsqueda de producto manual o por voz.
- Por voz: graba → Whisper transcribe → GPT-4o-mini extrae productos y cantidades → se emparejan contra el inventario con un algoritmo difuso (tolera acentos, mayúsculas, coincidencias parciales) que corre en el dispositivo, sin ida y vuelta al servidor por cada producto.
- **No depende de tener stock cargado**: si el producto existe en inventario, se descuenta stock (puede quedar en negativo); si no existe, la venta se registra igual con una línea libre.
- Métodos de pago: efectivo, Yape, Plin, Izipay, tarjeta, mixto. Al elegir Yape o Plin, se muestra automáticamente el QR de cobro del negocio (subido desde el panel admin).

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

### 5.6 Reportes
- PDF y Excel de ventas/fiados/compras por período (hoy, semana, mes).

### 5.7 Suscripciones y pagos (Culqi)
- 4 planes por cantidad de dispositivos — **Bodega Familiar** (1), **Local** (3 o 5), **Empresa** (10) — precios configurables desde la base de datos.
- Pago con tarjeta vía **Culqi Checkout Custom**, cargado en un WebView dentro de la app: los datos de tarjeta nunca tocan el backend ni el código de la app, solo se recibe un token de un solo uso que se envía al servidor para generar el cargo. El monto se calcula siempre en el servidor (nunca se confía en un monto enviado por el cliente).
- **Ciclo de vida:** cada pago activa el plan por **exactamente 30 días** desde la fecha de pago. No hay cobro recurrente automático todavía — renovar requiere que el dueño vuelva a pagar desde la app (o por WhatsApp si ya no puede entrar). Un job diario en el backend:
  - Envía un correo de aviso **2 días antes** del vencimiento.
  - Envía un correo de aviso **1 día antes**.
  - El día que vence, corta el servicio automáticamente: pasa el estado a `VENCIDA` y bloquea el **login** (no las lecturas de datos ya cargados — ningún dato se elimina, solo se corta el acceso). El login también valida esto en el momento mismo, por si el job diario aún no corrió.
- Trial: 14 días con límite de operaciones diarias; plan pago: operaciones ilimitadas (ver §8 sobre el costo real de esto).

### 5.8 Panel de administración
- Personalización visual (logo, colores, QR de Yape/Plin).
- Configuración técnica (clave OpenAI propia del negocio — opcional, si no se configura se usa la clave del sistema).
- Gestión de usuarios/empleados del negocio y sus permisos de admin.
- Ver y cerrar sesiones activas por dispositivo.
- Estadísticas globales de la plataforma (solo para el admin de la plataforma).

### 5.9 Voz e Inteligencia Artificial
Cada operación de voz sigue el mismo patrón: **Whisper transcribe → GPT extrae una estructura JSON → el usuario confirma antes de guardar** (nada se guarda automáticamente sin revisión). Ventas usa GPT-4o-mini (más económico, extracción de producto+cantidad); Fiados/Proveedores usa GPT-4o (mayor precisión en montos). Ver §8 para el análisis de costo por operación.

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
| Reportes | `GET /reportes/general?periodo=&formato=` |

Documentación interactiva disponible en `/docs` cuando `DEBUG=true`.

---

## 8. Costos de IA y modelo de precios

Cada operación de voz cuesta dinero real (Whisper + GPT). Con precios de OpenAI vigentes: Whisper ≈ US$0.006/min, GPT-4o-mini ≈ US$0.15/US$0.60 por millón de tokens (entrada/salida), GPT-4o ≈ US$2.50/US$10.00. A volúmenes reales de bodega (300–500 ventas/día por dispositivo), el costo de IA por dispositivo puede superar ampliamente lo que cobra el plan más barato si el uso de voz es intensivo — por eso los planes actuales están calibrados con margen, pero **siguen siendo de uso ilimitado sin un tope real todavía**. El siguiente paso recomendado (no implementado aún) es un modelo híbrido de cuota incluida + paquetes adicionales medidos, y ofrecer clave OpenAI propia con descuento para las cuentas más pesadas. El detalle completo del cálculo está fuera de este README por su extensión — ver el análisis de costos generado en conversaciones previas del proyecto.

---

## 9. Seguridad

- Contraseñas con hash (bcrypt), nunca en texto plano.
- JWT + registro de sesiones en base de datos, con expulsión del dispositivo más antiguo al superar el límite del plan.
- Aislamiento estricto por `negocio_id` en cada consulta — sin excepciones.
- Pagos: los datos de tarjeta nunca tocan el backend ni el JS de la app (Culqi Checkout Custom en WebView); la clave secreta de Culqi vive solo en el servidor; el monto de cada cargo se calcula en el servidor, nunca se confía en el del cliente.
- Recuperación de contraseña sin enumeración de usuarios (mismo mensaje genérico exista o no la cuenta).
- Los códigos de recuperación se almacenan hasheados (SHA-256), nunca en claro.

---

## 10. Variables de entorno (backend `.env`)

| Variable | Uso |
|---|---|
| `DATABASE_URL` | Conexión a PostgreSQL |
| `REDIS_URL` | Conexión a Redis |
| `SECRET_KEY` | Firma de JWT |
| `OPENAI_API_KEY` | Clave global de respaldo para voz (si el negocio no configuró la suya) |
| `CULQI_PUBLIC_KEY` / `CULQI_SECRET_KEY` | Credenciales de Culqi (también configurables desde `configuracion_sistema` en BD) |
| `TRIAL_DAYS` / `TRIAL_OPERATIONS_PER_DAY` | Parámetros del período de prueba |
| `RESEND_API_KEY` o `SMTP_*` | Envío de emails (recuperación de contraseña, avisos de vencimiento) |
| `AWS_REGION` / `AWS_S3_BUCKET` | Reservado para almacenamiento de reportes a futuro |

---

## 11. Desarrollo local

```bash
# Backend + base de datos + Redis
cd infra/docker
docker compose up -d
docker compose exec api alembic upgrade head   # aplicar migraciones

# Frontend
cd frontend
npm install
npx expo start
```

Cambios nativos (permisos, íconos, nuevas dependencias nativas como `react-native-webview`) requieren:

```bash
npx expo prebuild --clean
npx expo run:android
```

---

## 12. Migraciones de base de datos

El proyecto usa Alembic. **Importante:** el backend también corre `Base.metadata.create_all()` en modo `DEBUG` al arrancar, lo que crea tablas nuevas pero nunca altera columnas de tablas existentes — cualquier campo nuevo agregado a un modelo sin su migración correspondiente queda "invisible" para la base de datos real hasta que se escribe y aplica la migración. Esto ya causó varios bugs de producción durante el desarrollo (columnas inexistentes); se recomienda eventualmente desactivar `create_all` y depender 100% de Alembic.

Historial de migraciones: `0001` (QR de cobro + recuperación de contraseña) → `0002` (vínculo producto-fiado) → `0003` (IGV en compras a proveedor) → `0004` (precios de planes) → `0005` (flags de recordatorio de vencimiento).

---

## 13. Limitaciones conocidas

- **Solo Android** — ver [`LIMITANTES_ANDROID.md`](./LIMITANTES_ANDROID.md) para el detalle completo (sin modo offline, fragmentación de fabricantes, dependencia de WhatsApp instalado, etc.). La limitante más crítica ahí señalada es la ausencia de modo offline.
- **Sin facturación electrónica SUNAT** — la app no emite boletas/facturas electrónicas; solo lleva registro interno.
- **Sin cobro recurrente automático** — el pago de suscripción es manual cada 30 días, no hay auto-charge de la tarjeta guardada.
- **Sin autenticación 3D Secure** en el flujo de pago — algunos bancos podrían exigirla para aprobar el cargo.
- **Planes de uso ilimitado sin tope real** — riesgo de costo de IA no cubierto en cuentas muy intensivas (ver §8).
- Yape/PagoEfectivo como método de pago de la suscripción (vs. tarjeta) no está implementado, solo se acepta tarjeta.

---

## 14. Empresa desarrolladora

**Hamer AI & Data** — consultoría de ingeniería de datos, arquitectura de datos, LLM/RAG y automatización de procesos, Lima, Perú.
Sitio web: [hameraidata.com](https://hameraidata.com/) · [LinkedIn](https://www.linkedin.com/company/hamer-ai-data)
