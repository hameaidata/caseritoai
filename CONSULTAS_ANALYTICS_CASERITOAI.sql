-- ============================================================================
-- CONSULTAS DE ANALYTICS — CaseritoAI
-- Reportes y análisis de negocio basados en la estructura de BD
-- ============================================================================
-- Nota: Ajusta los nombres de tablas/columnas según tu estructura exacta
-- Estas consultas son plantillas que puedes usar en PostgreSQL/Python/BI Tools
-- ============================================================================

-- ============================================================================
-- 1. VENTAS POR DÍA
-- Muestra el total de ventas para cada día (útil para tableros diarios)
-- ============================================================================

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
ORDER BY fecha DESC;

-- ============================================================================
-- 2. VENTAS POR MES
-- Tendencia mensual de ventas (útil para análisis de crecimiento)
-- ============================================================================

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
ORDER BY año DESC, numero_mes DESC;

-- ============================================================================
-- 3. TOP 20 PRODUCTOS MÁS VENDIDOS
-- Por cantidad de unidades vendidas
-- ============================================================================

SELECT
    p.id,
    p.nombre AS producto,
    c.nombre AS categoria,
    SUM(dv.cantidad) AS unidades_vendidas,
    SUM(dv.cantidad * dv.precio_unitario) AS ingresos_totales,
    COUNT(DISTINCT v.id) AS numero_transacciones,
    AVG(dv.cantidad) AS cantidad_promedio_por_venta,
    ROUND((SUM(dv.cantidad) * 100.0) / (SELECT SUM(cantidad) FROM detalles_venta WHERE negocio_id = :negocio_id AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'), 2) AS porcentaje_del_total
FROM productos p
LEFT JOIN categorias c ON p.categoria_id = c.id
INNER JOIN detalles_venta dv ON p.id = dv.producto_id
INNER JOIN ventas v ON dv.venta_id = v.id
WHERE p.negocio_id = :negocio_id
    AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY p.id, p.nombre, c.nombre
ORDER BY unidades_vendidas DESC
LIMIT 20;

-- ============================================================================
-- 4. PRODUCTOS CON MAYOR UTILIDAD
-- Ganancia bruta por producto (ingresos - costo)
-- ============================================================================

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
LIMIT 20;

-- ============================================================================
-- 5. CATEGORÍAS MÁS VENDIDAS
-- Análisis por categoría (útil para decisiones de compra)
-- ============================================================================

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
ORDER BY ingresos_totales DESC;

-- ============================================================================
-- 6. ENTRADAS VS SALIDAS (Flujo de inventario)
-- Compras (entrada) vs Ventas (salida)
-- ============================================================================

SELECT
    DATE(DATE_TRUNC('week', k.fecha_creacion))::DATE AS semana,
    EXTRACT(YEAR FROM k.fecha_creacion) AS año,
    EXTRACT(WEEK FROM k.fecha_creacion) AS numero_semana,
    SUM(CASE WHEN k.tipo_movimiento = 'compra' THEN k.cantidad ELSE 0 END) AS entradas_unidades,
    SUM(CASE WHEN k.tipo_movimiento IN ('venta', 'fiado') THEN k.cantidad ELSE 0 END) AS salidas_unidades,
    SUM(CASE WHEN k.tipo_movimiento = 'compra' THEN k.cantidad ELSE 0 END) -
    SUM(CASE WHEN k.tipo_movimiento IN ('venta', 'fiado') THEN k.cantidad ELSE 0 END) AS balance_neto,
    COUNT(DISTINCT k.producto_id) AS productos_movidos
FROM kardex k
WHERE k.negocio_id = :negocio_id
    AND k.fecha_creacion >= CURRENT_DATE - INTERVAL '90 days'
GROUP BY DATE(DATE_TRUNC('week', k.fecha_creacion)),
         EXTRACT(YEAR FROM k.fecha_creacion),
         EXTRACT(WEEK FROM k.fecha_creacion)
ORDER BY año DESC, numero_semana DESC;

-- ============================================================================
-- 7. ROTACIÓN DE INVENTARIO
-- Indica cuántas veces se vende el stock (ventas/stock promedio)
-- Fórmula: (Costo de Bienes Vendidos / Stock Promedio) * período
-- ============================================================================

SELECT
    p.id,
    p.nombre AS producto,
    c.nombre AS categoria,
    ROUND(p.costo_promedio, 2) AS costo_unitario,
    SUM(dv.cantidad) AS unidades_vendidas_30d,
    SUM(dv.cantidad * p.costo_promedio) AS costo_bienes_vendidos,
    p.stock_actual AS stock_actual,
    CASE
        WHEN p.stock_actual > 0
        THEN ROUND((SUM(dv.cantidad) * p.costo_promedio) / (p.stock_actual * p.costo_promedio), 2)
        ELSE 0
    END AS rotacion_30_dias,
    CASE
        WHEN p.stock_actual > 0
        THEN ROUND(30.0 / ((SUM(dv.cantidad) * p.costo_promedio) / (p.stock_actual * p.costo_promedio)), 1)
        ELSE 999
    END AS dias_para_agotar_stock,
    CASE
        WHEN ROUND((SUM(dv.cantidad) * p.costo_promedio) / (p.stock_actual * p.costo_promedio), 2) < 1 THEN 'Lenta'
        WHEN ROUND((SUM(dv.cantidad) * p.costo_promedio) / (p.stock_actual * p.costo_promedio), 2) BETWEEN 1 AND 3 THEN 'Normal'
        ELSE 'Rápida'
    END AS velocidad_rotacion
FROM productos p
LEFT JOIN categorias c ON p.categoria_id = c.id
INNER JOIN detalles_venta dv ON p.id = dv.producto_id
INNER JOIN ventas v ON dv.venta_id = v.id
WHERE p.negocio_id = :negocio_id
    AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY p.id, p.nombre, c.nombre, p.costo_promedio, p.stock_actual
ORDER BY rotacion_30_dias DESC;

-- ============================================================================
-- 8. STOCK CRÍTICO
-- Productos que están cerca del mínimo o ya la pasaron
-- ============================================================================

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
ORDER BY estado DESC, stock_actual ASC;

-- ============================================================================
-- 9. PRODUCTOS SIN MOVIMIENTO
-- Productos que no se venden (dead stock / slow movers)
-- ============================================================================

SELECT
    p.id,
    p.nombre AS producto,
    c.nombre AS categoria,
    p.stock_actual,
    p.costo_promedio,
    (p.stock_actual * p.costo_promedio) AS valor_en_stock,
    p.fecha_creacion AS fecha_creacion_producto,
    COALESCE(MAX(v.fecha_creacion), p.fecha_creacion) AS ultima_venta,
    CURRENT_DATE - COALESCE(MAX(v.fecha_creacion)::DATE, p.fecha_creacion::DATE) AS dias_sin_venta,
    COUNT(dv.id) AS total_transacciones_todos_los_tiempos
FROM productos p
LEFT JOIN categorias c ON p.categoria_id = c.id
LEFT JOIN detalles_venta dv ON p.id = dv.producto_id
LEFT JOIN ventas v ON dv.venta_id = v.id AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '90 days'
WHERE p.negocio_id = :negocio_id
GROUP BY p.id, p.nombre, c.nombre, p.stock_actual, p.costo_promedio, p.fecha_creacion
HAVING COALESCE(MAX(v.fecha_creacion), p.fecha_creacion) < CURRENT_DATE - INTERVAL '30 days'
ORDER BY dias_sin_venta DESC;

-- ============================================================================
-- 10. TOP CLIENTES (por monto gastado)
-- Clientes que más aportan en ventas + fiados
-- ============================================================================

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
LIMIT 20;

-- ============================================================================
-- 11. VENTAS POR HORA
-- Identifica picos de demanda (útil para staffing)
-- ============================================================================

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
ORDER BY hora;

-- ============================================================================
-- 12. VENTAS POR DÍA DE LA SEMANA
-- Identifica cuáles días son más fuertes
-- ============================================================================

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
ORDER BY dia_numero;

-- ============================================================================
-- 13. CLASIFICACIÓN ABC
-- Clasifica productos por importancia (ventas acumuladas)
-- Clase A: 80% de ventas (20% de productos)
-- Clase B: 15% de ventas (30% de productos)
-- Clase C: 5% de ventas (50% de productos)
-- ============================================================================

WITH ventas_producto AS (
    SELECT
        p.id,
        p.nombre,
        c.nombre AS categoria,
        SUM(dv.cantidad * dv.precio_unitario) AS venta_total,
        SUM(dv.cantidad) AS unidades_vendidas
    FROM productos p
    LEFT JOIN categorias c ON p.categoria_id = c.id
    INNER JOIN detalles_venta dv ON p.id = dv.producto_id
    INNER JOIN ventas v ON dv.venta_id = v.id
    WHERE p.negocio_id = :negocio_id
        AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '90 days'
    GROUP BY p.id, p.nombre, c.nombre
),
venta_total_negocio AS (
    SELECT SUM(venta_total) AS total FROM ventas_producto
),
productos_ordenados AS (
    SELECT
        id,
        nombre,
        categoria,
        venta_total,
        unidades_vendidas,
        ROW_NUMBER() OVER (ORDER BY venta_total DESC) AS posicion,
        COUNT(*) OVER () AS total_productos,
        SUM(venta_total) OVER (ORDER BY venta_total DESC) AS venta_acumulada,
        ROUND((SUM(venta_total) OVER (ORDER BY venta_total DESC) * 100.0) / (SELECT total FROM venta_total_negocio), 2) AS porcentaje_acumulado
    FROM ventas_producto
)
SELECT
    posicion,
    nombre,
    categoria,
    venta_total,
    unidades_vendidas,
    porcentaje_acumulado,
    CASE
        WHEN porcentaje_acumulado <= 80 THEN 'A - Alto valor'
        WHEN porcentaje_acumulado <= 95 THEN 'B - Valor medio'
        ELSE 'C - Bajo valor'
    END AS clasificacion_abc
FROM productos_ordenados
ORDER BY posicion;

-- ============================================================================
-- 14. PRONÓSTICO DE REPOSICIÓN
-- Sugiere cuánto comprar basado en velocidad de venta
-- Fórmula: (Promedio diario últimos 30 días) * días de cobertura + stock mínimo
-- ============================================================================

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
    -- Sugerencia: llevar stock para 2 semanas
    ROUND(((SELECT AVG(cantidad) FROM detalles_venta
           WHERE producto_id = p.id
           AND fecha_creacion >= CURRENT_DATE - INTERVAL '30 days') * 14) + p.stock_minimo, 0) AS cantidad_sugerida_reorden,
    -- ¿Cuánto reponer ahora?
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
    AND p.stock_actual > 0  -- Excluye productos sin stock
ORDER BY inversion_sugerida DESC;

-- ============================================================================
-- BONUS: ANÁLISIS DE GANANCIA GENERAL
-- Resumen financiero del período
-- ============================================================================

SELECT
    :negocio_id AS negocio_id,
    CURRENT_DATE - INTERVAL '30 days' AS fecha_inicio,
    CURRENT_DATE AS fecha_fin,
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
LEFT JOIN movimientos_clientes mc ON v.cliente_id = mc.cliente_id AND mc.fecha_creacion >= CURRENT_DATE - INTERVAL '30 days'
WHERE v.negocio_id = :negocio_id
    AND v.fecha_creacion >= CURRENT_DATE - INTERVAL '30 days';

-- ============================================================================
-- NOTAS DE USO:
-- ============================================================================
-- 1. Reemplaza :negocio_id con el ID del negocio o usa parámetro parametrizado
-- 2. Ajusta los intervalos (30 days, 90 days) según necesidad
-- 3. Algunos nombres de tabla/columna pueden variar, verifica con tu schema
-- 4. Para usar en Python/FastAPI:
--    result = await db.execute(text(query), {"negocio_id": negocio_id})
-- 5. Estos queries son optimizados para Postgres, pueden requerir ajustes para MySQL
-- 6. Considera agregar índices en: fecha_creacion, negocio_id, producto_id, cliente_id
-- ============================================================================
