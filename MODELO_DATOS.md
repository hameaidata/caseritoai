# Modelo de datos — CaseritoAI

Diccionario de datos completo: las 25 tablas de la base (PostgreSQL/Neon), agrupadas por finalidad. Para cada tabla: columnas con tipo real, y al final "Llaves" con la clave primaria (PK) y las claves foráneas (FK) — las columnas que amarran cada tabla con otra.

Multi-tenant: casi todas las tablas llevan `negocio_id` — es la columna que aísla los datos de cada bodega/cliente. Ninguna consulta de la app cruza negocios sin `es_superadmin`.

Fuente: `backend/app/models/*.py` (leído directo del código, no de documentación previa).

---

## 1. Negocio y usuarios

### `negocios`
Tenant raíz — una fila por bodega/cliente de CaseritoAI.

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| nombre | String(200) | |
| celular | String(20) | |
| activo | Boolean | default true |
| created_at | DateTime(tz) | |
| updated_at | DateTime(tz) | |

**Llaves:** PK `id`. Sin FK (es la tabla raíz del tenant).

### `usuarios`
Empleados/dueños con acceso a la app, uno o más por negocio.

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| negocio_id | UUID | |
| nombre | String(200) | |
| email | String(255) | único, indexado |
| hashed_password | String(255) | bcrypt |
| es_admin | Boolean | default true — admin de SU negocio |
| es_superadmin | Boolean | default false — dueño de la plataforma (Hamer) |
| activo | Boolean | default true |
| created_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id`.

---

## 2. Configuración y sesiones

### `configuracion_sistema`
Fila única (singleton, `id=1`) — parámetros globales de toda la plataforma.

| Columna | Tipo | Notas |
|---|---|---|
| id | Integer | PK fija en 1 |
| culqi_public_key | String(200) | default `pk_test_...` |
| culqi_secret_key | String(200) | default `sk_test_...` |
| trial_days | Integer | default 14 |
| trial_operations_per_day | Integer | default 10 |
| plan_price_cents | Integer | default 2900 (legado) |
| plan_name | String(100) | default "Plan Pro" (legado) |
| max_dispositivos_por_negocio | Integer | default 3 |
| openai_api_key | String(200) | fallback global |
| plan_1_dispositivo_cents | Integer | default 3990 — Bodega Familiar |
| plan_3_dispositivos_cents | Integer | default 9990 — Local (3 disp.) |
| plan_5_dispositivos_cents | Integer | default 15990 — Local (5 disp.) |
| plan_10_dispositivos_cents | Integer | default 28990 — Empresa |
| created_at | DateTime(tz) | |
| updated_at | DateTime(tz) | |

**Llaves:** PK `id`. Sin FK.

### `configuracion_negocio`
Una fila por negocio — personalización y clave OpenAI propia.

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | `gen_random_uuid()` |
| negocio_id | UUID | único, indexado |
| openai_api_key | String(200) | nullable |
| max_dispositivos | Integer | nullable — null = usa el default de `configuracion_sistema` |
| color_primario | String(7) | hex, nullable |
| color_secundario | String(7) | hex, nullable |
| logo_base64 | Text | nullable |
| yape_qr_base64 | Text | nullable |
| plin_qr_base64 | Text | nullable |
| created_at | DateTime(tz) | |
| updated_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id` (única, 1:1).

### `sesiones_usuario`
Una fila por sesión/dispositivo conectado (JWT hasheado).

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | `gen_random_uuid()` |
| usuario_id | UUID | indexado |
| negocio_id | UUID | indexado |
| token_hash | String(64) | SHA-256 del JWT, único |
| activo | Boolean | default true |
| dispositivo | String(200) | nullable, ej. "Android / Expo Go" |
| ip_address | String(50) | nullable |
| created_at | DateTime(tz) | |
| expires_at | DateTime(tz) | |
| last_used_at | DateTime(tz) | |

**Llaves:** PK `id`. `usuario_id`/`negocio_id` están indexados pero **sin constraint de FK a nivel de base** (la relación la mantiene la app, no Postgres) — es la única tabla del modelo así. Índices compuestos: `(negocio_id, activo)`, `(usuario_id, activo)`.

### `tokens_recuperacion`
Códigos de recuperación de contraseña (6 dígitos, hasheados).

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | `gen_random_uuid()` |
| usuario_id | UUID | indexado |
| negocio_id | UUID | indexado |
| codigo_hash | String(64) | SHA-256, indexado |
| usado | Boolean | default false |
| expires_at | DateTime(tz) | 15 minutos desde creación |
| created_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `usuario_id` → `usuarios.id`, FK `negocio_id` → `negocios.id`. Índice compuesto `(usuario_id, usado)`.

---

## 3. Suscripciones y pagos

### `suscripciones`
Una fila por negocio — estado del plan.

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| negocio_id | UUID | único (1:1) |
| estado | Enum | `TRIAL` \| `ACTIVA` \| `VENCIDA` \| `CANCELADA` |
| trial_inicio | Date | default hoy |
| trial_dias | Integer | default 14 |
| trial_ops_por_dia | Integer | default 10 |
| plan_nombre | String(100) | nullable |
| plan_precio_cents | Integer | nullable |
| fecha_inicio_plan | Date | nullable |
| fecha_vencimiento | Date | nullable |
| renovacion_automatica | Boolean | default true |
| recordatorio_2d_enviado | Boolean | default false |
| recordatorio_1d_enviado | Boolean | default false |
| culqi_customer_id | String(100) | nullable |
| culqi_subscription_id | String(100) | nullable |
| solicitud_contacto_fecha | DateTime(tz) | nullable — pago manual mientras Culqi está pausado |
| solicitud_contacto_dispositivos | Integer | nullable |
| created_at | DateTime(tz) | |
| updated_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id` (única, 1:1).

### `pagos_suscripcion`
Historial de cada cobro (Culqi o manual).

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| suscripcion_id | UUID | |
| monto_cents | Integer | |
| moneda | String(3) | default "PEN" |
| culqi_charge_id | String(100) | nullable — null si el pago fue manual |
| estado | String(50) | default "exitoso" |
| periodo_inicio | Date | nullable |
| periodo_fin | Date | nullable |
| created_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `suscripcion_id` → `suscripciones.id`.

### `operaciones_diarias`
Contador de operaciones por negocio por día (límite del trial).

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| negocio_id | UUID | indexado |
| fecha | Date | indexado |
| cantidad | Integer | default 0 |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id`.

---

## 4. Clientes y fiados

### `clientes`
| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| negocio_id | UUID | indexado |
| codigo | String(20) | indexado, ej. CLI-000001 |
| nombre | String(200) | |
| celular | String(20) | |
| whatsapp_validado | Boolean | default false |
| es_favorito | Boolean | default false |
| estado | Enum | `ACTIVO` \| `INACTIVO` |
| saldo | Numeric(12,2) | default 0 — deuda actual (fuente de verdad) |
| notas | Text | nullable |
| created_at | DateTime(tz) | |
| updated_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id`. Índices compuestos: `(negocio_id, celular)`, `(negocio_id, nombre)`.

### `movimientos_clientes`
Cada fiado o pago de un cliente.

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| cliente_id | UUID | indexado |
| negocio_id | UUID | indexado |
| tipo | Enum | `FIADO` \| `PAGO` |
| descripcion | String(500) | nullable |
| monto | Numeric(12,2) | |
| saldo_anterior | Numeric(12,2) | |
| saldo_resultante | Numeric(12,2) | |
| transcripcion_voz | Text | nullable |
| eliminado | Boolean | default false — soft delete |
| created_at | DateTime(tz) | |
| producto_id | UUID | nullable — vínculo opcional a inventario |
| cantidad | Numeric(12,3) | nullable |

**Llaves:** PK `id`. FK `cliente_id` → `clientes.id`, FK `negocio_id` → `negocios.id`, FK `producto_id` → `productos.id` (nullable).

---

## 5. Proveedores y compras

### `proveedores`
| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| negocio_id | UUID | indexado |
| codigo | String(20) | indexado |
| nombre | String(200) | |
| celular | String(20) | nullable |
| ruc | String(11) | nullable |
| activo | Boolean | default true |
| saldo | Numeric(12,2) | default 0 — deuda con el proveedor |
| notas | Text | nullable |
| created_at | DateTime(tz) | |
| updated_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id`. Índice `(negocio_id, nombre)`.

### `movimientos_proveedores`
Cada compra o pago a un proveedor.

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| proveedor_id | UUID | indexado |
| negocio_id | UUID | indexado |
| tipo | Enum | `COMPRA` \| `PAGO` |
| descripcion | String(500) | nullable |
| monto | Numeric(12,2) | |
| saldo_anterior | Numeric(12,2) | |
| saldo_resultante | Numeric(12,2) | |
| transcripcion_voz | Text | nullable |
| eliminado | Boolean | default false |
| tiene_igv | Boolean | default false |
| subtotal_sin_igv | Numeric(12,2) | nullable |
| monto_igv | Numeric(12,2) | nullable |
| numero_comprobante | String(50) | nullable — factura/boleta del proveedor |
| created_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `proveedor_id` → `proveedores.id`, FK `negocio_id` → `negocios.id`.

### `detalles_compra`
Líneas de producto de cada compra.

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| movimiento_id | UUID | indexado |
| negocio_id | UUID | indexado |
| producto_id | UUID | indexado |
| descripcion | String(300) | |
| unidad_compra | String(10) | ej. CJA, DOC, UND |
| cantidad_compra | Float | |
| factor_conversion | Float | default 1.0 |
| cantidad_stock | Float | cantidad_compra × factor, en unidad de venta |
| costo_unitario_compra | Numeric(12,4) | |
| costo_unitario_stock | Numeric(12,4) | |
| subtotal | Numeric(12,2) | |

**Llaves:** PK `id`. FK `movimiento_id` → `movimientos_proveedores.id`, FK `negocio_id` → `negocios.id`, FK `producto_id` → `productos.id`.

---

## 6. Inventario

### `categorias`
| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| negocio_id | UUID | indexado |
| nombre | String(100) | |
| color | String(7) | hex, nullable |
| icono | String(50) | nullable |
| activo | Boolean | default true |
| created_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id`.

### `productos`
| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| negocio_id | UUID | indexado |
| codigo | String(30) | nullable, indexado — SKU/código de barras |
| nombre | String(200) | |
| descripcion | Text | nullable |
| categoria_id | UUID | nullable, indexado |
| proveedor_id | UUID | nullable — proveedor principal |
| unidad_venta | Enum(UnidadMedida) | default UND |
| unidad_compra | Enum(UnidadMedida) | default UND |
| factor_conversion | Float | default 1.0 |
| precio_venta | Numeric(12,2) | default 0 |
| costo_promedio | Numeric(12,4) | default 0 — costo promedio ponderado |
| stock_actual | Float | default 0 |
| stock_minimo | Float | default 0 |
| fecha_vencimiento | Date | nullable |
| dias_alerta_vencimiento | Integer | default 30 |
| afectacion_igv | Enum(AfectacionIGV) | default GRAVADO (10) |
| activo | Boolean | default true |
| created_at | DateTime(tz) | |
| updated_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id`, FK `categoria_id` → `categorias.id`, FK `proveedor_id` → `proveedores.id`. Índices: `(negocio_id, nombre)`, `(negocio_id, codigo)`.

### `kardex`
Historial de TODO movimiento de stock de cada producto.

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| negocio_id | UUID | indexado |
| producto_id | UUID | indexado |
| usuario_id | UUID | nullable |
| tipo | Enum(TipoKardex) | `ENTRADA_COMPRA` \| `SALIDA_VENTA` \| `AJUSTE_POSITIVO` \| `AJUSTE_NEGATIVO` \| `DEVOLUCION_VENTA` \| `DEVOLUCION_COMPRA` |
| cantidad | Float | siempre positivo; el tipo indica la dirección |
| costo_unitario | Numeric(12,4) | default 0 |
| precio_unitario | Numeric(12,2) | default 0 |
| saldo_resultante | Float | stock después del movimiento |
| referencia_tipo | String(20) | nullable — 'VENTA', 'COMPRA', 'AJUSTE' |
| referencia_id | UUID | nullable — **sin FK** (referencia polimórfica, apunta a distintas tablas según `referencia_tipo`) |
| descripcion | String(500) | nullable |
| created_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id`, FK `producto_id` → `productos.id`, FK `usuario_id` → `usuarios.id` (nullable). Índice `(negocio_id, producto_id)`.

---

## 7. Ventas

### `ventas`
| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| negocio_id | UUID | indexado |
| usuario_id | UUID | nullable |
| codigo | String(20) | indexado, ej. VTA-000001 |
| tipo_pago | Enum(TipoPago) | `CONTADO` \| `CREDITO` |
| metodo_pago | Enum(MetodoPago) | nullable (null si es crédito) — `EFECTIVO`\|`YAPE`\|`PLIN`\|`IZIPAY`\|`TARJETA`\|`MIXTO` |
| cliente_id | UUID | nullable |
| movimiento_fiado_id | UUID | nullable — si es CREDITO, apunta al fiado que se generó |
| subtotal | Numeric(12,2) | |
| igv | Numeric(12,2) | default 0 |
| total | Numeric(12,2) | |
| estado | Enum(EstadoVenta) | `ACTIVA` \| `ANULADA` |
| notas | Text | nullable |
| created_at | DateTime(tz) | |

**Llaves:** PK `id`. FK `negocio_id` → `negocios.id`, FK `usuario_id` → `usuarios.id`, FK `cliente_id` → `clientes.id`, FK `movimiento_fiado_id` → `movimientos_clientes.id`. Índices: `(negocio_id)`, `(negocio_id, cliente_id)`.

### `detalles_venta`
Líneas de producto de cada venta.

| Columna | Tipo | Notas |
|---|---|---|
| id | UUID | |
| venta_id | UUID | indexado |
| negocio_id | UUID | indexado |
| producto_id | UUID | nullable — línea libre si no está en inventario |
| descripcion | String(300) | nombre del producto al momento de vender |
| cantidad | Numeric(12,3) | |
| precio_unitario | Numeric(12,2) | |
| descuento | Numeric(12,2) | default 0 |
| subtotal | Numeric(12,2) | |
| costo_unitario | Numeric(12,4) | default 0 — costo congelado al momento (para margen histórico real) |

**Llaves:** PK `id`. FK `venta_id` → `ventas.id`, FK `negocio_id` → `negocios.id`, FK `producto_id` → `productos.id` (nullable).

---

## 8. Reportes / analytics

> **Estado: creadas en el código, todavía NO desplegadas en ninguna base real** — el commit que las crea (`8a536b7`, migración `0008_reportes_dashboard.py`) sigue sin pushear a GitHub. Todas son snapshots agregados, llenados por stored procedures (`sp_refrescar_reporte_*`), no historial transaccional — por eso ninguna tiene columna `id` propia, su identidad es la combinación negocio + dimensión.

### `reporte_ventas_diario`
| Columna | Tipo | Notas |
|---|---|---|
| negocio_id | UUID | **PK compuesta** |
| fecha | Date | **PK compuesta** |
| cantidad_transacciones | Integer | default 0 |
| venta_total | Numeric(12,2) | default 0 |
| ticket_promedio | Numeric(12,2) | default 0 |
| venta_efectivo | Numeric(12,2) | default 0 |
| venta_yape_plin | Numeric(12,2) | default 0 |
| venta_tarjeta | Numeric(12,2) | default 0 |
| venta_mixto | Numeric(12,2) | default 0 |
| actualizado_at | DateTime(tz) | |

**Llaves:** PK `(negocio_id, fecha)`. FK `negocio_id` → `negocios.id`.

### `reporte_ventas_hora`
| Columna | Tipo | Notas |
|---|---|---|
| negocio_id | UUID | **PK compuesta** |
| hora | SmallInteger | **PK compuesta** — 0 a 23 |
| cantidad_transacciones | Integer | default 0 |
| venta_total | Numeric(12,2) | default 0 |
| ticket_promedio | Numeric(12,2) | default 0 |
| porcentaje_transacciones | Numeric(5,2) | default 0 |
| actualizado_at | DateTime(tz) | |

**Llaves:** PK `(negocio_id, hora)`. FK `negocio_id` → `negocios.id`.

### `reporte_ventas_dia_semana`
| Columna | Tipo | Notas |
|---|---|---|
| negocio_id | UUID | **PK compuesta** |
| dia_semana | SmallInteger | **PK compuesta** — 0=domingo … 6=sábado (EXTRACT DOW) |
| cantidad_transacciones | Integer | default 0 |
| venta_total | Numeric(12,2) | default 0 |
| ticket_promedio | Numeric(12,2) | default 0 |
| porcentaje_transacciones | Numeric(5,2) | default 0 |
| actualizado_at | DateTime(tz) | |

**Llaves:** PK `(negocio_id, dia_semana)`. FK `negocio_id` → `negocios.id`.

### `reporte_producto_resumen`
| Columna | Tipo | Notas |
|---|---|---|
| negocio_id | UUID | **PK compuesta** |
| producto_id | UUID | **PK compuesta** |
| unidades_vendidas | Numeric(12,3) | default 0 |
| numero_transacciones | Integer | default 0 |
| ingresos | Numeric(12,2) | default 0 |
| costo_total | Numeric(12,2) | default 0 |
| utilidad | Numeric(12,2) | default 0 |
| margen_pct | Numeric(6,2) | nullable |
| porcentaje_ventas_negocio | Numeric(6,2) | nullable |
| clasificacion_abc | String(1) | nullable — 'A'/'B'/'C' |
| stock_actual | Float | nullable |
| stock_minimo | Float | nullable |
| estado_stock | String(10) | nullable — 'CRITICO'/'BAJO'/'NORMAL' |
| dias_sin_venta | Integer | nullable |
| rotacion | Numeric(8,2) | nullable |
| velocidad_rotacion | String(10) | nullable — 'Lenta'/'Normal'/'Rapida' |
| venta_promedio_diaria | Numeric(10,3) | nullable |
| cantidad_sugerida_reorden | Numeric(10,2) | nullable |
| inversion_sugerida | Numeric(12,2) | nullable |
| accion_recomendada | String(10) | nullable — 'COMPRAR'/'ESPERAR' |
| actualizado_at | DateTime(tz) | |

**Llaves:** PK `(negocio_id, producto_id)`. FK `negocio_id` → `negocios.id`, FK `producto_id` → `productos.id`.

### `reporte_cliente_resumen`
| Columna | Tipo | Notas |
|---|---|---|
| negocio_id | UUID | **PK compuesta** |
| cliente_id | UUID | **PK compuesta** |
| numero_ventas_contado | Integer | default 0 |
| numero_fiados | Integer | default 0 |
| total_ventas_contado | Numeric(12,2) | default 0 |
| total_fiados | Numeric(12,2) | default 0 |
| total_pagos | Numeric(12,2) | default 0 |
| deuda_actual | Numeric(12,2) | default 0 — copiado de `clientes.saldo` |
| estado_credito | String(10) | nullable — 'NORMAL'/'MODERADO'/'RIESGO' |
| ultima_transaccion | DateTime(tz) | nullable |
| actualizado_at | DateTime(tz) | |

**Llaves:** PK `(negocio_id, cliente_id)`. FK `negocio_id` → `negocios.id`, FK `cliente_id` → `clientes.id`.

### `reporte_financiero_mensual`
| Columna | Tipo | Notas |
|---|---|---|
| negocio_id | UUID | **PK compuesta** |
| mes | Date | **PK compuesta** — truncado al día 1 |
| ingresos_ventas_contado | Numeric(12,2) | default 0 |
| ingresos_cobros_fiado | Numeric(12,2) | default 0 |
| costo_bienes_vendidos | Numeric(12,2) | default 0 |
| utilidad_bruta | Numeric(12,2) | default 0 |
| margen_bruto_pct | Numeric(6,2) | nullable |
| cantidad_transacciones | Integer | default 0 |
| actualizado_at | DateTime(tz) | |

**Llaves:** PK `(negocio_id, mes)`. FK `negocio_id` → `negocios.id`.

---

## Resumen de relaciones (llaves de amarre)

Todo cuelga de `negocios.id` — es la llave que aísla cada tenant. Las cadenas de dependencia más largas:

- `negocios` → `usuarios` → `sesiones_usuario` / `tokens_recuperacion`
- `negocios` → `clientes` → `movimientos_clientes` → (opcional) `productos`
- `negocios` → `proveedores` → `movimientos_proveedores` → `detalles_compra` → `productos`
- `negocios` → `categorias` → `productos` → `kardex`
- `negocios` → `ventas` → `detalles_venta` → (opcional) `productos`; `ventas` también referencia `clientes` y, si es crédito, `movimientos_clientes` (vía `movimiento_fiado_id`)
- `negocios` → `suscripciones` → `pagos_suscripcion`
- `negocios` → `reporte_*` (las 6 tablas de analytics, cada una además referencia su dimensión: `productos` o `clientes` según corresponda)
