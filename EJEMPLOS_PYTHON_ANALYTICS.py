# ============================================================================
# EJEMPLOS DE USO EN PYTHON - CaseritoAI Analytics
# Cómo usar las consultas SQL en FastAPI / AsyncPG
# ============================================================================

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timedelta
from typing import List, Dict, Any

# ============================================================================
# 1. VENTAS POR DÍA (Últimos 90 días)
# ============================================================================

async def get_ventas_por_dia(db: AsyncSession, negocio_id: int) -> List[Dict[str, Any]]:
    """
    Retorna ventas totales por cada día.
    Útil para: Dashboard diario, gráficos de tendencia
    """
    query = text("""
        SELECT
            DATE(v.fecha_creacion) AS fecha,
            COUNT(v.id) AS cantidad_transacciones,
            SUM(v.monto_total) AS venta_total,
            AVG(v.monto_total) AS ticket_promedio,
            STRING_AGG(DISTINCT v.metodo_pago, ', ') AS metodos_usados
        FROM ventas v
        WHERE v.negocio_id = :negocio_id
            AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '90 days'
        GROUP BY DATE(v.fecha_creacion)
        ORDER BY fecha DESC
    """)

    result = await db.execute(query, {"negocio_id": negocio_id})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# 2. VENTAS POR MES (Últimos 24 meses)
# ============================================================================

async def get_ventas_por_mes(db: AsyncSession, negocio_id: int) -> List[Dict[str, Any]]:
    """
    Retorna tendencia mensual de ventas.
    Útil para: Análisis de crecimiento, comparación año vs año
    """
    query = text("""
        SELECT
            DATE_TRUNC('month', v.fecha_creacion)::DATE AS mes,
            EXTRACT(YEAR FROM v.fecha_creacion) AS año,
            EXTRACT(MONTH FROM v.fecha_creacion) AS numero_mes,
            COUNT(v.id) AS cantidad_transacciones,
            SUM(v.monto_total) AS venta_total,
            AVG(v.monto_total) AS ticket_promedio,
            MAX(v.monto_total) AS venta_maxima,
            MIN(v.monto_total) AS venta_minima
        FROM ventas v
        WHERE v.negocio_id = :negocio_id
            AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '24 months'
        GROUP BY DATE_TRUNC('month', v.fecha_creacion),
                 EXTRACT(YEAR FROM v.fecha_creacion),
                 EXTRACT(MONTH FROM v.fecha_creacion)
        ORDER BY año DESC, numero_mes DESC
    """)

    result = await db.execute(query, {"negocio_id": negocio_id})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# 3. TOP 20 PRODUCTOS MÁS VENDIDOS
# ============================================================================

async def get_top_20_productos(db: AsyncSession, negocio_id: int, dias: int = 30) -> List[Dict[str, Any]]:
    """
    Retorna los 20 productos más vendidos.
    Parámetros:
        - negocio_id: ID del negocio
        - dias: Período a analizar (default: 30)
    """
    query = text("""
        SELECT
            p.id,
            p.nombre AS producto,
            c.nombre AS categoria,
            SUM(dv.cantidad) AS unidades_vendidas,
            SUM(dv.cantidad * dv.precio_unitario) AS ingresos_totales,
            COUNT(DISTINCT v.id) AS numero_transacciones,
            AVG(dv.cantidad) AS cantidad_promedio_por_venta,
            ROUND((SUM(dv.cantidad) * 100.0) / (SELECT SUM(cantidad) FROM detalles_venta WHERE negocio_id = :negocio_id AND fecha_creacion >= CURRENT_DATE - INTERVAL :dias || ' days'), 2) AS porcentaje_del_total
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        INNER JOIN detalles_venta dv ON p.id = dv.producto_id
        INNER JOIN ventas v ON dv.venta_id = v.id
        WHERE p.negocio_id = :negocio_id
            AND v.fecha_creacion >= CURRENT_DATE - INTERVAL :dias || ' days'
        GROUP BY p.id, p.nombre, c.nombre
        ORDER BY unidades_vendidas DESC
        LIMIT 20
    """)

    result = await db.execute(query, {"negocio_id": negocio_id, "dias": dias})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# 4. PRODUCTOS CON MAYOR UTILIDAD
# ============================================================================

async def get_productos_mayor_utilidad(db: AsyncSession, negocio_id: int, limite: int = 20) -> List[Dict[str, Any]]:
    """
    Retorna productos ordenados por utilidad total (ganancia bruta).
    Parámetros:
        - negocio_id: ID del negocio
        - limite: Cantidad de productos a retornar (default: 20)
    """
    query = text("""
        SELECT
            p.id,
            p.nombre AS producto,
            c.nombre AS categoria,
            SUM(dv.cantidad) AS unidades_vendidas,
            ROUND(AVG(p.costo_promedio), 2) AS costo_unitario_promedio,
            ROUND(AVG(dv.precio_unitario), 2) AS precio_venta_promedio,
            ROUND(AVG(dv.precio_unitario - p.costo_promedio), 2) AS utilidad_unitaria,
            SUM(dv.cantidad * (dv.precio_unitario - p.costo_promedio)) AS utilidad_total,
            ROUND(((SUM(dv.cantidad * (dv.precio_unitario - p.costo_promedio))) / (SUM(dv.cantidad * dv.precio_unitario))) * 100, 2) AS margen_porcentaje
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        INNER JOIN detalles_venta dv ON p.id = dv.producto_id
        INNER JOIN ventas v ON dv.venta_id = v.id
        WHERE p.negocio_id = :negocio_id
            AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'
            AND p.costo_promedio > 0
        GROUP BY p.id, p.nombre, c.nombre
        HAVING SUM(dv.cantidad) > 0
        ORDER BY utilidad_total DESC
        LIMIT :limite
    """)

    result = await db.execute(query, {"negocio_id": negocio_id, "limite": limite})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# 5. CATEGORÍAS MÁS VENDIDAS
# ============================================================================

async def get_categorias_vendidas(db: AsyncSession, negocio_id: int) -> List[Dict[str, Any]]:
    """
    Análisis de ventas por categoría.
    Útil para: Decisiones de compra, foco de marketing
    """
    query = text("""
        SELECT
            c.id,
            c.nombre AS categoria,
            COUNT(DISTINCT p.id) AS cantidad_productos,
            SUM(dv.cantidad) AS unidades_vendidas,
            SUM(dv.cantidad * dv.precio_unitario) AS ingresos_totales,
            SUM(dv.cantidad * (dv.precio_unitario - p.costo_promedio)) AS utilidad_total,
            ROUND(AVG(dv.cantidad), 2) AS unidades_promedio_por_venta,
            ROUND((SUM(dv.cantidad * dv.precio_unitario) * 100.0) / (SELECT SUM(monto_total) FROM ventas WHERE negocio_id = :negocio_id AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'), 2) AS porcentaje_del_total
        FROM categorias c
        INNER JOIN productos p ON c.id = p.categoria_id
        INNER JOIN detalles_venta dv ON p.id = dv.producto_id
        INNER JOIN ventas v ON dv.venta_id = v.id
        WHERE c.negocio_id = :negocio_id
            AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'
        GROUP BY c.id, c.nombre
        ORDER BY ingresos_totales DESC
    """)

    result = await db.execute(query, {"negocio_id": negocio_id})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# 6. STOCK CRÍTICO (Productos que necesitan reorden)
# ============================================================================

async def get_stock_critico(db: AsyncSession, negocio_id: int) -> List[Dict[str, Any]]:
    """
    Retorna productos que están cerca del stock mínimo.
    Ideal para: Alertas automáticas, decisiones de compra
    """
    query = text("""
        SELECT
            p.id,
            p.nombre AS producto,
            c.nombre AS categoria,
            p.stock_actual,
            p.stock_minimo,
            CASE
                WHEN p.stock_actual < p.stock_minimo THEN 'CRÍTICO'
                WHEN p.stock_actual < (p.stock_minimo * 1.5) THEN 'BAJO'
                ELSE 'NORMAL'
            END AS estado,
            (p.stock_minimo - p.stock_actual) AS unidades_faltantes,
            CASE
                WHEN (SELECT AVG(cantidad) FROM detalles_venta WHERE producto_id = p.id AND fecha_creacion >= CURRENT_DATE - INTERVAL '7 days') > 0
                THEN ROUND((p.stock_minimo - p.stock_actual) / (SELECT AVG(cantidad) FROM detalles_venta WHERE producto_id = p.id AND fecha_creacion >= CURRENT_DATE - INTERVAL '7 days'), 1)
                ELSE 999
            END AS dias_para_stock_minimo,
            p.costo_promedio,
            ROUND((p.stock_minimo - p.stock_actual) * p.costo_promedio, 2) AS costo_faltante
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        WHERE p.negocio_id = :negocio_id
            AND p.stock_actual <= (p.stock_minimo * 1.5)
        ORDER BY estado DESC, stock_actual ASC
    """)

    result = await db.execute(query, {"negocio_id": negocio_id})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# 7. TOP CLIENTES (por monto gastado)
# ============================================================================

async def get_top_clientes(db: AsyncSession, negocio_id: int, limite: int = 20) -> List[Dict[str, Any]]:
    """
    Retorna los mejores clientes por monto de compras + fiados.
    Útil para: CRM, retención de clientes
    """
    query = text("""
        SELECT
            cl.id,
            cl.nombre AS cliente,
            COUNT(DISTINCT CASE WHEN v.id IS NOT NULL THEN v.id END) AS numero_ventas,
            COUNT(DISTINCT CASE WHEN mc.id IS NOT NULL THEN mc.id END) AS numero_fiados,
            SUM(CASE WHEN v.id IS NOT NULL THEN v.monto_total ELSE 0 END) AS total_ventas_contado,
            SUM(CASE WHEN mc.tipo = 'fiado' THEN mc.monto ELSE 0 END) AS total_fiados,
            SUM(CASE WHEN mc.tipo = 'pago' THEN mc.monto ELSE 0 END) AS total_pagos_recibidos,
            SUM(CASE WHEN mc.tipo = 'fiado' THEN mc.monto ELSE 0 END) -
            SUM(CASE WHEN mc.tipo = 'pago' THEN mc.monto ELSE 0 END) AS deuda_actual,
            COALESCE(MAX(v.fecha_creacion), MAX(mc.fecha_creacion)) AS ultima_transaccion,
            CASE
                WHEN SUM(CASE WHEN mc.tipo = 'fiado' THEN mc.monto ELSE 0 END) -
                     SUM(CASE WHEN mc.tipo = 'pago' THEN mc.monto ELSE 0 END) > 500 THEN 'RIESGO'
                WHEN SUM(CASE WHEN mc.tipo = 'fiado' THEN mc.monto ELSE 0 END) -
                     SUM(CASE WHEN mc.tipo = 'pago' THEN mc.monto ELSE 0 END) > 200 THEN 'MODERADO'
                ELSE 'NORMAL'
            END AS estado_credito
        FROM clientes cl
        LEFT JOIN ventas v ON cl.id = v.cliente_id AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '90 days'
        LEFT JOIN movimientos_clientes mc ON cl.id = mc.cliente_id AND mc.fecha_creacion >= CURRENT_DATE - INTERVAL '90 days'
        WHERE cl.negocio_id = :negocio_id
        GROUP BY cl.id, cl.nombre
        HAVING SUM(CASE WHEN v.id IS NOT NULL THEN v.monto_total ELSE 0 END) +
               SUM(CASE WHEN mc.tipo = 'fiado' THEN mc.monto ELSE 0 END) > 0
        ORDER BY total_ventas_contado + total_fiados DESC
        LIMIT :limite
    """)

    result = await db.execute(query, {"negocio_id": negocio_id, "limite": limite})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# 8. VENTAS POR HORA (Picos de demanda)
# ============================================================================

async def get_ventas_por_hora(db: AsyncSession, negocio_id: int) -> List[Dict[str, Any]]:
    """
    Identifica a qué horas hay más venta.
    Útil para: Staffing, optimización de horarios
    """
    query = text("""
        SELECT
            EXTRACT(HOUR FROM v.fecha_creacion)::INT AS hora,
            COUNT(v.id) AS cantidad_transacciones,
            SUM(v.monto_total) AS venta_total,
            AVG(v.monto_total) AS ticket_promedio,
            ROUND((COUNT(v.id) * 100.0) / (SELECT COUNT(*) FROM ventas WHERE negocio_id = :negocio_id AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'), 2) AS porcentaje_diario
        FROM ventas v
        WHERE v.negocio_id = :negocio_id
            AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'
        GROUP BY EXTRACT(HOUR FROM v.fecha_creacion)
        ORDER BY hora
    """)

    result = await db.execute(query, {"negocio_id": negocio_id})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# 9. VENTAS POR DÍA DE LA SEMANA
# ============================================================================

async def get_ventas_por_dia_semana(db: AsyncSession, negocio_id: int) -> List[Dict[str, Any]]:
    """
    Cuáles días de la semana venden más.
    Útil para: Ajuste de inventario, marketing temporal
    """
    query = text("""
        SELECT
            EXTRACT(DOW FROM v.fecha_creacion)::INT AS dia_numero,
            CASE EXTRACT(DOW FROM v.fecha_creacion)::INT
                WHEN 0 THEN 'Domingo'
                WHEN 1 THEN 'Lunes'
                WHEN 2 THEN 'Martes'
                WHEN 3 THEN 'Miércoles'
                WHEN 4 THEN 'Jueves'
                WHEN 5 THEN 'Viernes'
                WHEN 6 THEN 'Sábado'
            END AS dia_semana,
            COUNT(v.id) AS cantidad_transacciones,
            SUM(v.monto_total) AS venta_total,
            AVG(v.monto_total) AS ticket_promedio,
            MAX(v.monto_total) AS venta_maxima,
            ROUND((COUNT(v.id) * 100.0) / (SELECT COUNT(*) FROM ventas WHERE negocio_id = :negocio_id AND fecha_creacion >= CURRENT_DATE - INTERVAL '4 weeks'), 2) AS porcentaje_semanal
        FROM ventas v
        WHERE v.negocio_id = :negocio_id
            AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '4 weeks'
        GROUP BY EXTRACT(DOW FROM v.fecha_creacion)
        ORDER BY dia_numero
    """)

    result = await db.execute(query, {"negocio_id": negocio_id})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# 10. PRONÓSTICO DE REPOSICIÓN
# ============================================================================

async def get_pronostico_reposicion(db: AsyncSession, negocio_id: int) -> List[Dict[str, Any]]:
    """
    Sugiere cuánto comprar basado en velocidad de venta histórica.
    Útil para: Decisiones de compra automáticas, evitar stock-out
    """
    query = text("""
        SELECT
            p.id,
            p.nombre AS producto,
            c.nombre AS categoria,
            p.stock_actual,
            p.stock_minimo,
            ROUND((SELECT AVG(cantidad) FROM detalles_venta
                   WHERE producto_id = p.id
                   AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'), 2) AS venta_promedio_diaria,
            ROUND((SELECT AVG(cantidad) FROM detalles_venta
                   WHERE producto_id = p.id
                   AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days') * 7, 0) AS venta_promedio_semanal,
            ROUND((SELECT AVG(cantidad) FROM detalles_venta
                   WHERE producto_id = p.id
                   AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days') * 30, 0) AS venta_promedio_mensual,
            ROUND(((SELECT AVG(cantidad) FROM detalles_venta
                   WHERE producto_id = p.id
                   AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days') * 14) + p.stock_minimo, 0) AS cantidad_sugerida_reorden,
            ROUND(((SELECT AVG(cantidad) FROM detalles_venta
                   WHERE producto_id = p.id
                   AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days') * 14) + p.stock_minimo - p.stock_actual, 0) AS unidades_a_comprar_ahora,
            p.costo_promedio,
            ROUND((((SELECT AVG(cantidad) FROM detalles_venta
                   WHERE producto_id = p.id
                   AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days') * 14) + p.stock_minimo - p.stock_actual) * p.costo_promedio, 2) AS inversion_sugerida,
            CASE
                WHEN ROUND(((SELECT AVG(cantidad) FROM detalles_venta
                           WHERE producto_id = p.id
                           AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days') * 14) + p.stock_minimo - p.stock_actual, 0) > 0
                THEN 'COMPRAR'
                ELSE 'ESPERAR'
            END AS accion_recomendada
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        WHERE p.negocio_id = :negocio_id
            AND p.stock_actual > 0
        ORDER BY inversion_sugerida DESC
    """)

    result = await db.execute(query, {"negocio_id": negocio_id})
    return [dict(row._mapping) for row in result.fetchall()]


# ============================================================================
# RESUMEN FINANCIERO DEL PERÍODO
# ============================================================================

async def get_resumen_financiero(db: AsyncSession, negocio_id: int, dias: int = 30) -> Dict[str, Any]:
    """
    Resumen financiero general del período.
    Parámetros:
        - negocio_id: ID del negocio
        - dias: Período a analizar (default: 30)
    """
    query = text("""
        SELECT
            COUNT(DISTINCT v.id) AS total_transacciones_venta,
            SUM(v.monto_total) AS ingresos_ventas_contado,
            SUM(CASE WHEN mc.tipo = 'fiado' THEN mc.monto ELSE 0 END) AS total_fiados_realizados,
            SUM(CASE WHEN mc.tipo = 'pago' THEN mc.monto ELSE 0 END) AS total_cobros_fiados,
            SUM(CASE WHEN v.id IS NOT NULL THEN dv.cantidad * dv.precio_unitario ELSE 0 END) AS venta_bruta_total,
            SUM(CASE WHEN v.id IS NOT NULL THEN dv.cantidad * p.costo_promedio ELSE 0 END) AS costo_bienes_vendidos,
            SUM(CASE WHEN v.id IS NOT NULL THEN (dv.cantidad * dv.precio_unitario) - (dv.cantidad * p.costo_promedio) ELSE 0 END) AS utilidad_bruta,
            ROUND((SUM(CASE WHEN v.id IS NOT NULL THEN (dv.cantidad * dv.precio_unitario) - (dv.cantidad * p.costo_promedio) ELSE 0 END) * 100.0) / SUM(CASE WHEN v.id IS NOT NULL THEN dv.cantidad * dv.precio_unitario ELSE 0 END), 2) AS margen_bruto_porcentaje
        FROM ventas v
        LEFT JOIN detalles_venta dv ON v.id = dv.venta_id
        LEFT JOIN productos p ON dv.producto_id = p.id
        LEFT JOIN movimientos_clientes mc ON v.cliente_id = mc.cliente_id AND mc.fecha_creacion >= CURRENT_DATE - INTERVAL :dias || ' days'
        WHERE v.negocio_id = :negocio_id
            AND v.fecha_creacion >= CURRENT_DATE - INTERVAL :dias || ' days'
    """)

    result = await db.execute(query, {"negocio_id": negocio_id, "dias": dias})
    row = result.fetchone()
    return dict(row._mapping) if row else {}


# ============================================================================
# EJEMPLO DE ENDPOINT FASTAPI
# ============================================================================

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])

@router.get("/dashboard/{negocio_id}")
async def get_dashboard(negocio_id: int, db: AsyncSession = Depends(get_db)):
    """
    Endpoint que retorna el dashboard completo de un negocio.
    Combina múltiples consultas para dar una visión general.
    """
    return {
        "resumen_financiero": await get_resumen_financiero(db, negocio_id),
        "ventas_por_dia": await get_ventas_por_dia(db, negocio_id),
        "top_productos": await get_top_20_productos(db, negocio_id),
        "categorias": await get_categorias_vendidas(db, negocio_id),
        "top_clientes": await get_top_clientes(db, negocio_id, 10),
        "stock_critico": await get_stock_critico(db, negocio_id),
        "pronostico_reposicion": await get_pronostico_reposicion(db, negocio_id),
        "ventas_por_hora": await get_ventas_por_hora(db, negocio_id),
        "ventas_por_dia_semana": await get_ventas_por_dia_semana(db, negocio_id),
    }

@router.get("/productos/mayor-utilidad/{negocio_id}")
async def get_mayor_utilidad(negocio_id: int, db: AsyncSession = Depends(get_db)):
    """Retorna productos con mayor utilidad."""
    return await get_productos_mayor_utilidad(db, negocio_id)

@router.get("/inventario/critico/{negocio_id}")
async def get_inventario_critico(negocio_id: int, db: AsyncSession = Depends(get_db)):
    """Retorna productos con stock crítico."""
    return await get_stock_critico(db, negocio_id)

@router.get("/inventario/reposicion/{negocio_id}")
async def get_reposicion(negocio_id: int, db: AsyncSession = Depends(get_db)):
    """Retorna sugerencias de reposición."""
    return await get_pronosicion_reposicion(db, negocio_id)

# ============================================================================
# NOTAS:
# ============================================================================
# 1. Estas funciones son async - usarlas en contexto async/await
# 2. El parámetro 'db' viene de Depends(get_db) en FastAPI
# 3. Puedes cachear resultados con Redis para optimizar
# 4. Considera agregar paginación en resultados grandes
# 5. Los índices en la BD aceleran significativamente estas queries
# ============================================================================
