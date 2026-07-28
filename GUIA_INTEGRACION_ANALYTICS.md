# GUÍA DE INTEGRACIÓN ANALYTICS — CaseritoAI
## Cómo conectar las consultas con herramientas de visualización y reportes

---

## TABLA DE CONTENIDOS

1. [Resumen ejecutivo](#resumen-ejecutivo)
2. [Arquitectura recomendada](#arquitectura-recomendada)
3. [Paso 1: Preparar la base de datos](#paso-1-preparar-la-base-de-datos)
4. [Paso 2: Crear vistas SQL (Views)](#paso-2-crear-vistas-sql-views)
5. [Paso 3: Integración con FastAPI](#paso-3-integración-con-fastapi)
6. [Paso 4: Herramientas de BI](#paso-4-herramientas-de-bi)
7. [Paso 5: Dashboards en tiempo real](#paso-5-dashboards-en-tiempo-real)
8. [Optimización y performance](#optimización-y-performance)
9. [Seguridad y acceso](#seguridad-y-acceso)

---

## RESUMEN EJECUTIVO

Tienes **14 consultas SQL** listas para analytics. Ahora necesitas:

1. **Definir índices** en la BD para acelerar las queries
2. **Crear vistas SQL** para reutilizar consultas complejas
3. **Exponer endpoints FastAPI** para que el frontend consuma los datos
4. **Conectar una herramienta de BI** (Grafana, Metabase, PowerBI, etc.) o
5. **Mostrar dashboards en tiempo real** en la app web

---

## ARQUITECTURA RECOMENDADA

```
┌─────────────────────────────────────────────────────┐
│  CaseritoAI App (Frontend React Native)             │
│  - Dashboard del negocio                             │
│  - Reportes PDF/Excel                                │
└────────────────────┬────────────────────────────────┘
                     │ HTTP API
                     ▼
┌─────────────────────────────────────────────────────┐
│  FastAPI Backend (Python)                           │
│  - Endpoints /api/v1/analytics/*                    │
│  - Consultas preparadas, validadas                  │
└────────────────────┬────────────────────────────────┘
                     │ SQL Queries
                     ▼
┌─────────────────────────────────────────────────────┐
│  PostgreSQL (Neon) + Vistas SQL                     │
│  - 14 vistas de analytics                           │
│  - Índices optimizados                              │
│  - Restricción por negocio_id (seguridad)          │
└─────────────────────────────────────────────────────┘
                     │
        ┌────────────┼────────────┐
        ▼            ▼            ▼
    ┌────────┐  ┌────────┐  ┌──────────┐
    │Grafana │  │Metabase│  │Google    │
    │(BI)    │  │(BI)    │  │Sheets API│
    └────────┘  └────────┘  └──────────┘
    (Dashboards en tiempo real)
```

---

## PASO 1: PREPARAR LA BASE DE DATOS

### 1.1 Crear índices para optimizar queries

```sql
-- Índices para ventas
CREATE INDEX idx_ventas_negocio_fecha 
  ON ventas(negocio_id, fecha_creacion DESC);

CREATE INDEX idx_ventas_metodo_pago 
  ON ventas(negocio_id, metodo_pago);

-- Índices para detalles de venta
CREATE INDEX idx_detalles_venta_producto 
  ON detalles_venta(producto_id, fecha_creacion DESC);

CREATE INDEX idx_detalles_venta_venta 
  ON detalles_venta(venta_id);

-- Índices para productos
CREATE INDEX idx_productos_negocio_categoria 
  ON productos(negocio_id, categoria_id);

CREATE INDEX idx_productos_stock 
  ON productos(negocio_id, stock_actual, stock_minimo);

-- Índices para clientes
CREATE INDEX idx_clientes_negocio 
  ON clientes(negocio_id);

CREATE INDEX idx_movimientos_clientes_cliente 
  ON movimientos_clientes(cliente_id, fecha_creacion DESC);

-- Índices para kardex
CREATE INDEX idx_kardex_producto_fecha 
  ON kardex(producto_id, fecha_creacion DESC);

CREATE INDEX idx_kardex_tipo_movimiento 
  ON kardex(tipo_movimiento, fecha_creacion DESC);

-- Índices para categorías
CREATE INDEX idx_categorias_negocio 
  ON categorias(negocio_id);
```

**Impacto esperado:** Queries de +70% más rápidas

---

## PASO 2: CREAR VISTAS SQL (Views)

Las vistas permiten reutilizar consultas complejas sin copiar código.

### 2.1 Vista: Ventas por día

```sql
CREATE VIEW vw_ventas_por_dia AS
SELECT
    negocio_id,
    DATE(fecha_creacion) AS fecha,
    COUNT(id) AS cantidad_transacciones,
    SUM(monto_total) AS venta_total,
    AVG(monto_total) AS ticket_promedio,
    STRING_AGG(DISTINCT metodo_pago, ', ') AS metodos_usados
FROM ventas
WHERE fecha_creacion >= CURRENT_DATE - INTERVAL '90 days'
GROUP BY negocio_id, DATE(fecha_creacion);
```

### 2.2 Vista: Top productos

```sql
CREATE VIEW vw_top_productos AS
SELECT
    p.negocio_id,
    p.id,
    p.nombre,
    c.nombre AS categoria,
    SUM(dv.cantidad) AS unidades_vendidas,
    SUM(dv.cantidad * dv.precio_unitario) AS ingresos_totales,
    AVG(dv.cantidad) AS cantidad_promedio_por_venta
FROM productos p
LEFT JOIN categorias c ON p.categoria_id = c.id
INNER JOIN detalles_venta dv ON p.id = dv.producto_id
INNER JOIN ventas v ON dv.venta_id = v.id
WHERE v.fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY p.negocio_id, p.id, p.nombre, c.nombre
ORDER BY unidades_vendidas DESC;
```

### 2.3 Vista: Stock crítico

```sql
CREATE VIEW vw_stock_critico AS
SELECT
    negocio_id,
    id,
    nombre,
    stock_actual,
    stock_minimo,
    CASE
        WHEN stock_actual < stock_minimo THEN 'CRÍTICO'
        WHEN stock_actual < (stock_minimo * 1.5) THEN 'BAJO'
        ELSE 'NORMAL'
    END AS estado,
    (stock_minimo - stock_actual) AS unidades_faltantes
FROM productos
WHERE stock_actual <= (stock_minimo * 1.5)
  AND negocio_id IS NOT NULL;
```

**Ventaja:** Las vistas se usan como tablas normales en consultas posteriores.

---

## PASO 3: INTEGRACIÓN CON FASTAPI

### 3.1 Crear endpoint base para analytics

```python
# backend/app/api/v1/endpoints/analytics.py

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.database import get_db

router = APIRouter(prefix="/analytics", tags=["analytics"])

# ============================================================================
# Endpoint Dashboard Completo
# ============================================================================

@router.get("/dashboard/{negocio_id}")
async def get_dashboard(
    negocio_id: int,
    periodo: str = Query("30d", description="30d, 90d, 1y"),
    db: AsyncSession = Depends(get_db)
):
    """
    Retorna el dashboard completo de un negocio.
    
    Parámetros:
    - negocio_id: ID del negocio
    - periodo: 30d (default), 90d, o 1y
    
    Retorna:
    - Resumen financiero
    - Gráficos (ventas diarias, top productos, etc.)
    - Alertas (stock crítico, fiados vencidos, etc.)
    """
    
    # Calcular intervalo
    if periodo == "90d":
        interval = "90 days"
    elif periodo == "1y":
        interval = "1 year"
    else:
        interval = "30 days"
    
    # Ejecutar consultas en paralelo (async)
    queries = {
        "resumen": get_resumen_financiero(db, negocio_id, interval),
        "ventas_diarias": get_ventas_por_dia_periodo(db, negocio_id, interval),
        "top_productos": get_top_productos_periodo(db, negocio_id, interval),
        "categorias": get_categorias_vendidas_periodo(db, negocio_id, interval),
        "stock_critico": get_stock_critico(db, negocio_id),
        "top_clientes": get_top_clientes(db, negocio_id, 10),
    }
    
    results = await asyncio.gather(
        queries["resumen"],
        queries["ventas_diarias"],
        queries["top_productos"],
        queries["categorias"],
        queries["stock_critico"],
        queries["top_clientes"],
    )
    
    return {
        "periodo": periodo,
        "negocio_id": negocio_id,
        "resumen_financiero": results[0],
        "ventas_diarias": results[1],
        "top_productos": results[2],
        "categorias": results[3],
        "alertas": {
            "stock_critico": results[4],
        },
        "top_clientes": results[5],
    }

# ============================================================================
# Endpoint de Reportes por categoría
# ============================================================================

@router.get("/reportes/productos/{negocio_id}")
async def get_reporte_productos(
    negocio_id: int,
    clasificacion: str = Query("todos", description="todos, abc, sin-movimiento"),
    db: AsyncSession = Depends(get_db)
):
    """
    Retorna análisis detallado de productos.
    
    Clasificaciones:
    - todos: Todos los productos
    - abc: Clasificación ABC
    - sin-movimiento: Dead stock (sin venta en 30 días)
    """
    
    if clasificacion == "abc":
        # Retorna clasificación ABC
        pass
    elif clasificacion == "sin-movimiento":
        # Retorna productos sin movimiento
        pass
    else:
        # Todos
        pass

# ============================================================================
# Endpoint de alertas
# ============================================================================

@router.get("/alertas/{negocio_id}")
async def get_alertas(negocio_id: int, db: AsyncSession = Depends(get_db)):
    """
    Retorna todas las alertas del negocio:
    - Stock crítico
    - Fiados vencidos
    - Productos por vencer
    - Proveedores con saldo alto
    """
    
    alerts = {
        "stock_critico": await get_stock_critico(db, negocio_id),
        "fiados_vencidos": await get_fiados_vencidos(db, negocio_id),
        "productos_por_vencer": await get_productos_por_vencer(db, negocio_id),
    }
    
    return {
        "total_alertas": sum(len(v) for v in alerts.values()),
        "alertas": alerts,
    }
```

### 3.2 Registrar el router en main.py

```python
# backend/app/main.py

from app.api.v1.endpoints import analytics

app.include_router(analytics.router, prefix="/api/v1")

# Ahora los endpoints están disponibles en:
# GET /api/v1/analytics/dashboard/{negocio_id}
# GET /api/v1/analytics/reportes/productos/{negocio_id}
# GET /api/v1/analytics/alertas/{negocio_id}
```

---

## PASO 4: HERRAMIENTAS DE BI

### Opción A: Metabase (Recomendado para pyme)

**Ventajas:**
- Interfaz simple, sin código
- Conecta directo a PostgreSQL
- Dashboards bonitos
- Alertas automáticas
- Compartir reportes por email

**Instalación:**

```bash
# Docker
docker run -d -p 3000:3000 metabase/metabase

# Luego:
# 1. Accede a http://localhost:3000
# 2. Conecta tu base de datos Neon
# 3. Crea queries visuales
# 4. Arma dashboards
```

**Ejemplo de query en Metabase:**
```
Selecciona FROM vw_ventas_por_dia
WHERE fecha >= hace 30 días
Agrupa por fecha
Visualiza como: Gráfico de líneas
```

### Opción B: Grafana (Para datos en tiempo real)

**Ventajas:**
- Tiempo real (WebSocket)
- Alertas sofisticadas
- Múltiples fuentes de datos
- Profesional

**Instalación:**

```bash
docker run -d -p 3000:3000 grafana/grafana
```

**Conexión a PostgreSQL:**
1. Data Sources → Add PostgreSQL
2. Host: neon.postgres.vercel.com
3. Database: tu_db
4. User: tu_usuario
5. Password: tu_contraseña
6. Test connection

**Dashboard JSON de ejemplo:**

```json
{
  "dashboard": {
    "title": "CaseritoAI - Dashboard Operacional",
    "panels": [
      {
        "title": "Ventas hoy",
        "targets": [
          {
            "rawSql": "SELECT SUM(monto_total) FROM vw_ventas_por_dia WHERE fecha = CURRENT_DATE"
          }
        ],
        "type": "stat"
      },
      {
        "title": "Top 10 productos",
        "targets": [
          {
            "rawSql": "SELECT nombre, unidades_vendidas FROM vw_top_productos LIMIT 10"
          }
        ],
        "type": "table"
      },
      {
        "title": "Stock crítico",
        "targets": [
          {
            "rawSql": "SELECT COUNT(*) FROM vw_stock_critico WHERE estado = 'CRÍTICO'"
          }
        ],
        "type": "stat",
        "alert": {
          "conditions": [
            {
              "evaluator": {"params": [0], "type": "gt"}
            }
          ]
        }
      }
    ]
  }
}
```

### Opción C: Power BI (Para análisis profundo)

**Ventajas:**
- Muy potente
- Integración con Excel
- DAX (lenguaje para cálculos avanzados)

**Instalación:**
1. Descargar Power BI Desktop (Windows/Mac)
2. Get Data → PostgreSQL
3. Conectar a tu BD Neon
4. Importar vistas
5. Crear visualizaciones

---

## PASO 5: DASHBOARDS EN TIEMPO REAL

Si quieres mostrar un dashboard **dentro de la app React** (no en herramienta externa), usa:

### Opción A: Chart.js + React

```javascript
// frontend/src/components/DashboardCharts.tsx

import { LineChart, Line, XAxis, YAxis, CartesianGrid } from 'recharts';
import { useEffect, useState } from 'react';
import api from '@/services/api';

export function DashboardCharts({ negocioId }) {
  const [ventasData, setVentasData] = useState([]);
  
  useEffect(() => {
    // Llamar al endpoint de analytics cada 30 segundos
    const fetchData = async () => {
      const response = await api.get(`/analytics/dashboard/${negocioId}?periodo=30d`);
      setVentasData(response.data.ventas_diarias);
    };
    
    fetchData();
    const interval = setInterval(fetchData, 30000); // Refrescar cada 30s
    return () => clearInterval(interval);
  }, [negocioId]);
  
  return (
    <LineChart width={800} height={400} data={ventasData}>
      <CartesianGrid strokeDasharray="3 3" />
      <XAxis dataKey="fecha" />
      <YAxis />
      <Line type="monotone" dataKey="venta_total" stroke="#8884d8" />
    </LineChart>
  );
}
```

### Opción B: Tableau Public (Embebido)

1. Conecta Tableau a tu BD PostgreSQL
2. Crea dashboard
3. Publica en Tableau Public
4. Obtén el código embed
5. Inserta en tu app:

```html
<div class='tableauPlaceholder'>
  <iframe src='https://public.tableau.com/views/...'></iframe>
</div>
```

---

## OPTIMIZACIÓN Y PERFORMANCE

### Caching de resultados

Las consultas analytics son **pesadas** (múltiples JOINs). Cachealas:

```python
# backend/app/services/cache_service.py

import redis
from datetime import timedelta

redis_client = redis.Redis(host='localhost', port=6379)

async def get_dashboard_cached(negocio_id: int, periodo: str = "30d"):
    cache_key = f"dashboard:{negocio_id}:{periodo}"
    
    # Intenta obtener del cache
    cached = redis_client.get(cache_key)
    if cached:
        return json.loads(cached)
    
    # Si no está en cache, ejecuta la query
    dashboard = await get_dashboard(negocio_id, periodo)
    
    # Guarda en cache por 15 minutos
    redis_client.setex(cache_key, timedelta(minutes=15), json.dumps(dashboard))
    
    return dashboard
```

### Paginación de resultados grandes

```python
@router.get("/productos/{negocio_id}")
async def get_productos(
    negocio_id: int,
    skip: int = Query(0),
    limit: int = Query(20),
    db: AsyncSession = Depends(get_db)
):
    """
    Retorna productos con paginación.
    Por defecto: 20 productos por página.
    """
    offset = skip * limit
    
    query = text("""
        SELECT * FROM vw_top_productos
        WHERE negocio_id = :negocio_id
        ORDER BY unidades_vendidas DESC
        LIMIT :limit OFFSET :offset
    """)
    
    result = await db.execute(query, {
        "negocio_id": negocio_id,
        "limit": limit,
        "offset": offset
    })
    
    return result.fetchall()
```

---

## SEGURIDAD Y ACCESO

### Restricción por negocio_id

**Todos** los endpoints de analytics deben validar que el usuario pertenece al negocio:

```python
from app.middleware.suscripcion import verificar_negocio

@router.get("/dashboard/{negocio_id}")
async def get_dashboard(
    negocio_id: int,
    current_user: Usuario = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Verifica que el usuario pertenece a este negocio
    await verificar_negocio(current_user, negocio_id, db)
    
    # Ahora sí, retorna datos
    return await get_dashboard_data(negocio_id, db)
```

### Auditoría de acceso

Registra quién accede a qué reportes:

```python
# backend/app/models/auditoria.py

class AccesoReporte(Base):
    __tablename__ = "acceso_reportes"
    
    id = Column(Integer, primary_key=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"))
    negocio_id = Column(Integer, ForeignKey("negocios.id"))
    reporte = Column(String)  # "dashboard", "top_productos", etc.
    fecha = Column(DateTime, default=datetime.utcnow)
    ip = Column(String)
```

---

## CHECKLIST DE IMPLEMENTACIÓN

- [ ] **Índices creados** — Todas las tablas tienen índices óptimos
- [ ] **Vistas SQL creadas** — Las 14 vistas están en la BD
- [ ] **Endpoints FastAPI** — Los 14+ endpoints están funcionales
- [ ] **Caching** — Redis configurado para cachear resultados
- [ ] **Herramienta BI elegida** — Metabase, Grafana o Power BI instalado
- [ ] **Dashboards creados** — Al menos 3 dashboards funcionales
- [ ] **Alertas configuradas** — Stock crítico, fiados vencidos, etc.
- [ ] **Seguridad validada** — Restricción por negocio_id en todos lados
- [ ] **Performance medido** — Queries ejecutan en <2 segundos
- [ ] **Documentación** — Endpoints documentados en Swagger

---

## PRÓXIMOS PASOS

1. **Implementa indices** (máximo impacto, mínimo esfuerzo)
2. **Crea vistas SQL** (reutilización de código)
3. **Expone endpoints FastAPI** (consumo desde frontend)
4. **Instala Metabase o Grafana** (visualización profesional)
5. **Crea dashboards** (toma de decisiones)
6. **Configura alertas** (proactividad)

Con esto, tendrás un **sistema de analytics profesional** al alcance de bodegueros peruanos.

---
