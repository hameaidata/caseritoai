"""tablas de reportes/analytics + stored procedures de refresco por negocio

Revision ID: 0008
Revises: 0007
Create Date: 2026-07-29

Contexto: el usuario pidió dashboards de analytics (ventas, productos,
clientes, financiero) para la app, y específicamente que se implementen
como TABLAS de reporte llenadas por stored procedures — no cálculo al vuelo
en cada request del endpoint de reportes.

Tablas nuevas (ver app/models/reporte.py para el detalle de columnas):
  - reporte_ventas_diario     (negocio_id, fecha)
  - reporte_ventas_hora       (negocio_id, hora)
  - reporte_ventas_dia_semana (negocio_id, dia_semana)
  - reporte_producto_resumen  (negocio_id, producto_id)
  - reporte_cliente_resumen   (negocio_id, cliente_id)
  - reporte_financiero_mensual(negocio_id, mes)

Stored procedures nuevos (PL/pgSQL, uno por tabla + un orquestador):
  sp_refrescar_reporte_ventas_diario(p_negocio_id uuid, p_dias int = 90)
  sp_refrescar_reporte_ventas_hora(p_negocio_id uuid, p_dias int = 30)
  sp_refrescar_reporte_ventas_dia_semana(p_negocio_id uuid, p_semanas int = 4)
  sp_refrescar_reporte_producto_resumen(p_negocio_id uuid, p_dias int = 30)
  sp_refrescar_reporte_cliente_resumen(p_negocio_id uuid, p_dias int = 90)
  sp_refrescar_reporte_financiero_mensual(p_negocio_id uuid, p_meses int = 12)
  sp_refrescar_reportes_negocio(p_negocio_id uuid)  -- llama a los 6 de arriba

CADA procedimiento: 1) borra SOLO las filas de reporte del negocio_id
recibido, 2) las vuelve a insertar desde las tablas operativas. Nunca toca
filas de otro negocio_id — mismo principio de aislamiento multi-tenant que
el resto de la app (ver README.md §2/§9). Se invocan con
`CALL sp_refrescar_reportes_negocio('<uuid-del-negocio>');` — el service de
Python que los llama (pendiente, fuera de esta migración) decide cuándo:
al abrir el dashboard si el último refresco es viejo, o por un cron propio.

Nota sobre nombres de columnas: las queries SQL que sirvieron de base para
este diseño referenciaban `fecha_creacion` y `monto_total`, que NO EXISTEN
en el esquema real — las columnas reales son `created_at` y `total`
(ventas), `created_at` y `monto` (movimientos_clientes) — ver
app/models/venta.py y app/models/cliente.py. Todo lo de abajo usa los
nombres reales, confirmados leyendo los modelos antes de escribir esto.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers
revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


PROCEDURES = [
    # ── 1. Ventas por día — ventana rodante de p_dias (default 90) ─────────
    """
    CREATE OR REPLACE PROCEDURE sp_refrescar_reporte_ventas_diario(
        p_negocio_id uuid, p_dias int DEFAULT 90
    )
    LANGUAGE plpgsql AS $$
    BEGIN
        DELETE FROM reporte_ventas_diario WHERE negocio_id = p_negocio_id;

        INSERT INTO reporte_ventas_diario (
            negocio_id, fecha, cantidad_transacciones, venta_total,
            ticket_promedio, venta_efectivo, venta_yape_plin, venta_tarjeta,
            venta_mixto, actualizado_at
        )
        SELECT
            p_negocio_id,
            DATE(v.created_at),
            COUNT(*),
            SUM(v.total),
            ROUND(AVG(v.total), 2),
            SUM(CASE WHEN v.metodo_pago = 'EFECTIVO' THEN v.total ELSE 0 END),
            SUM(CASE WHEN v.metodo_pago IN ('YAPE','PLIN') THEN v.total ELSE 0 END),
            SUM(CASE WHEN v.metodo_pago IN ('TARJETA','IZIPAY') THEN v.total ELSE 0 END),
            SUM(CASE WHEN v.metodo_pago = 'MIXTO' THEN v.total ELSE 0 END),
            now()
        FROM ventas v
        WHERE v.negocio_id = p_negocio_id
          AND v.estado = 'ACTIVA'
          AND v.created_at >= CURRENT_DATE - (p_dias || ' days')::interval
        GROUP BY DATE(v.created_at);
    END;
    $$;
    """,

    # ── 2. Ventas por hora — horas pico, ventana p_dias (default 30) ───────
    """
    CREATE OR REPLACE PROCEDURE sp_refrescar_reporte_ventas_hora(
        p_negocio_id uuid, p_dias int DEFAULT 30
    )
    LANGUAGE plpgsql AS $$
    DECLARE
        v_total int;
    BEGIN
        DELETE FROM reporte_ventas_hora WHERE negocio_id = p_negocio_id;

        SELECT COUNT(*) INTO v_total
        FROM ventas v
        WHERE v.negocio_id = p_negocio_id AND v.estado = 'ACTIVA'
          AND v.created_at >= CURRENT_DATE - (p_dias || ' days')::interval;

        INSERT INTO reporte_ventas_hora (
            negocio_id, hora, cantidad_transacciones, venta_total,
            ticket_promedio, porcentaje_transacciones, actualizado_at
        )
        SELECT
            p_negocio_id,
            EXTRACT(HOUR FROM v.created_at)::smallint,
            COUNT(*),
            SUM(v.total),
            ROUND(AVG(v.total), 2),
            CASE WHEN v_total > 0 THEN ROUND((COUNT(*) * 100.0) / v_total, 2) ELSE 0 END,
            now()
        FROM ventas v
        WHERE v.negocio_id = p_negocio_id AND v.estado = 'ACTIVA'
          AND v.created_at >= CURRENT_DATE - (p_dias || ' days')::interval
        GROUP BY EXTRACT(HOUR FROM v.created_at);
    END;
    $$;
    """,

    # ── 3. Ventas por día de la semana — ventana p_semanas (default 4) ─────
    """
    CREATE OR REPLACE PROCEDURE sp_refrescar_reporte_ventas_dia_semana(
        p_negocio_id uuid, p_semanas int DEFAULT 4
    )
    LANGUAGE plpgsql AS $$
    DECLARE
        v_total int;
    BEGIN
        DELETE FROM reporte_ventas_dia_semana WHERE negocio_id = p_negocio_id;

        SELECT COUNT(*) INTO v_total
        FROM ventas v
        WHERE v.negocio_id = p_negocio_id AND v.estado = 'ACTIVA'
          AND v.created_at >= CURRENT_DATE - (p_semanas * 7 || ' days')::interval;

        INSERT INTO reporte_ventas_dia_semana (
            negocio_id, dia_semana, cantidad_transacciones, venta_total,
            ticket_promedio, porcentaje_transacciones, actualizado_at
        )
        SELECT
            p_negocio_id,
            EXTRACT(DOW FROM v.created_at)::smallint,
            COUNT(*),
            SUM(v.total),
            ROUND(AVG(v.total), 2),
            CASE WHEN v_total > 0 THEN ROUND((COUNT(*) * 100.0) / v_total, 2) ELSE 0 END,
            now()
        FROM ventas v
        WHERE v.negocio_id = p_negocio_id AND v.estado = 'ACTIVA'
          AND v.created_at >= CURRENT_DATE - (p_semanas * 7 || ' days')::interval
        GROUP BY EXTRACT(DOW FROM v.created_at);
    END;
    $$;
    """,

    # ── 4. Resumen por producto — incluye TODO producto activo (para dead
    #      stock), ventas de la ventana p_dias (default 30) ────────────────
    """
    CREATE OR REPLACE PROCEDURE sp_refrescar_reporte_producto_resumen(
        p_negocio_id uuid, p_dias int DEFAULT 30
    )
    LANGUAGE plpgsql AS $$
    BEGIN
        DELETE FROM reporte_producto_resumen WHERE negocio_id = p_negocio_id;

        INSERT INTO reporte_producto_resumen (
            negocio_id, producto_id, unidades_vendidas, numero_transacciones,
            ingresos, costo_total, utilidad, margen_pct, porcentaje_ventas_negocio,
            clasificacion_abc, stock_actual, stock_minimo, estado_stock,
            dias_sin_venta, rotacion, velocidad_rotacion, venta_promedio_diaria,
            cantidad_sugerida_reorden, inversion_sugerida, accion_recomendada,
            actualizado_at
        )
        WITH ventas_producto AS (
            SELECT
                dv.producto_id,
                SUM(dv.cantidad) AS unidades_vendidas,
                COUNT(DISTINCT dv.venta_id) AS numero_transacciones,
                SUM(dv.cantidad * dv.precio_unitario) AS ingresos,
                SUM(dv.cantidad * dv.costo_unitario) AS costo_total
            FROM detalles_venta dv
            INNER JOIN ventas v ON v.id = dv.venta_id
            WHERE dv.negocio_id = p_negocio_id AND v.estado = 'ACTIVA'
              AND dv.producto_id IS NOT NULL
              AND v.created_at >= CURRENT_DATE - (p_dias || ' days')::interval
            GROUP BY dv.producto_id
        ),
        ultima_venta AS (
            -- Última venta histórica (sin límite de ventana) — un producto
            -- pudo venderse hace meses, no solo "nunca en 30 días".
            SELECT dv.producto_id, MAX(v.created_at) AS fecha_ultima_venta
            FROM detalles_venta dv
            INNER JOIN ventas v ON v.id = dv.venta_id
            WHERE dv.negocio_id = p_negocio_id AND v.estado = 'ACTIVA'
              AND dv.producto_id IS NOT NULL
            GROUP BY dv.producto_id
        ),
        total_negocio AS (
            SELECT COALESCE(SUM(ingresos), 0) AS total FROM ventas_producto
        ),
        clasificados AS (
            SELECT
                vp.producto_id,
                ROUND((SUM(vp.ingresos) OVER (ORDER BY vp.ingresos DESC, vp.producto_id) * 100.0)
                      / NULLIF((SELECT total FROM total_negocio), 0), 2) AS pct_acumulado
            FROM ventas_producto vp
        )
        SELECT
            p_negocio_id,
            p.id,
            COALESCE(vp.unidades_vendidas, 0),
            COALESCE(vp.numero_transacciones, 0),
            COALESCE(vp.ingresos, 0),
            COALESCE(vp.costo_total, 0),
            COALESCE(vp.ingresos, 0) - COALESCE(vp.costo_total, 0),
            CASE WHEN COALESCE(vp.ingresos, 0) > 0
                 THEN ROUND(((vp.ingresos - vp.costo_total) * 100.0) / vp.ingresos, 2)
                 ELSE NULL END,
            CASE WHEN (SELECT total FROM total_negocio) > 0
                 THEN ROUND((COALESCE(vp.ingresos, 0) * 100.0) / (SELECT total FROM total_negocio), 2)
                 ELSE NULL END,
            CASE
                WHEN vp.producto_id IS NULL THEN NULL
                WHEN c.pct_acumulado <= 80 THEN 'A'
                WHEN c.pct_acumulado <= 95 THEN 'B'
                ELSE 'C'
            END,
            p.stock_actual,
            p.stock_minimo,
            CASE
                WHEN p.stock_actual < p.stock_minimo THEN 'CRITICO'
                WHEN p.stock_actual < (p.stock_minimo * 1.5) THEN 'BAJO'
                ELSE 'NORMAL'
            END,
            CASE WHEN uv.fecha_ultima_venta IS NOT NULL
                 THEN (CURRENT_DATE - uv.fecha_ultima_venta::date)
                 ELSE (CURRENT_DATE - p.created_at::date)
            END,
            CASE WHEN p.stock_actual > 0 AND vp.unidades_vendidas IS NOT NULL
                 THEN ROUND((vp.unidades_vendidas / p.stock_actual)::numeric, 2)
                 ELSE NULL END,
            CASE
                WHEN p.stock_actual IS NULL OR p.stock_actual = 0 OR vp.unidades_vendidas IS NULL THEN NULL
                WHEN (vp.unidades_vendidas / p.stock_actual) < 1 THEN 'Lenta'
                WHEN (vp.unidades_vendidas / p.stock_actual) <= 3 THEN 'Normal'
                ELSE 'Rapida'
            END,
            CASE WHEN vp.unidades_vendidas IS NOT NULL
                 THEN ROUND((vp.unidades_vendidas / p_dias)::numeric, 3)
                 ELSE 0 END,
            GREATEST(ROUND((COALESCE(vp.unidades_vendidas, 0) / p_dias * 14
                            + p.stock_minimo - p.stock_actual)::numeric, 2), 0),
            GREATEST(ROUND((COALESCE(vp.unidades_vendidas, 0) / p_dias * 14
                            + p.stock_minimo - p.stock_actual)::numeric, 2), 0) * p.costo_promedio,
            CASE WHEN GREATEST(ROUND((COALESCE(vp.unidades_vendidas, 0) / p_dias * 14
                                      + p.stock_minimo - p.stock_actual)::numeric, 2), 0) > 0
                 THEN 'COMPRAR' ELSE 'ESPERAR' END,
            now()
        FROM productos p
        LEFT JOIN ventas_producto vp ON vp.producto_id = p.id
        LEFT JOIN ultima_venta uv ON uv.producto_id = p.id
        LEFT JOIN clasificados c ON c.producto_id = p.id
        WHERE p.negocio_id = p_negocio_id AND p.activo = true;
    END;
    $$;
    """,

    # ── 5. Resumen por cliente — incluye TODO cliente activo, ventana
    #      p_dias (default 90) para los totales de la ventana; deuda_actual
    #      viene directo de clientes.saldo (no se recalcula) ───────────────
    """
    CREATE OR REPLACE PROCEDURE sp_refrescar_reporte_cliente_resumen(
        p_negocio_id uuid, p_dias int DEFAULT 90
    )
    LANGUAGE plpgsql AS $$
    BEGIN
        DELETE FROM reporte_cliente_resumen WHERE negocio_id = p_negocio_id;

        INSERT INTO reporte_cliente_resumen (
            negocio_id, cliente_id, numero_ventas_contado, numero_fiados,
            total_ventas_contado, total_fiados, total_pagos, deuda_actual,
            estado_credito, ultima_transaccion, actualizado_at
        )
        WITH ventas_cliente AS (
            SELECT v.cliente_id, COUNT(*) AS numero_ventas, SUM(v.total) AS total_ventas
            FROM ventas v
            WHERE v.negocio_id = p_negocio_id AND v.estado = 'ACTIVA'
              AND v.cliente_id IS NOT NULL AND v.tipo_pago = 'CONTADO'
              AND v.created_at >= CURRENT_DATE - (p_dias || ' days')::interval
            GROUP BY v.cliente_id
        ),
        fiados_cliente AS (
            SELECT
                mc.cliente_id,
                COUNT(*) FILTER (WHERE mc.tipo = 'FIADO') AS numero_fiados,
                COALESCE(SUM(mc.monto) FILTER (WHERE mc.tipo = 'FIADO'), 0) AS total_fiados,
                COALESCE(SUM(mc.monto) FILTER (WHERE mc.tipo = 'PAGO'), 0) AS total_pagos
            FROM movimientos_clientes mc
            WHERE mc.negocio_id = p_negocio_id AND mc.eliminado = false
              AND mc.created_at >= CURRENT_DATE - (p_dias || ' days')::interval
            GROUP BY mc.cliente_id
        ),
        ultima_actividad AS (
            SELECT cliente_id, MAX(fecha) AS ultima FROM (
                SELECT cliente_id, created_at AS fecha FROM ventas
                WHERE negocio_id = p_negocio_id AND estado = 'ACTIVA' AND cliente_id IS NOT NULL
                UNION ALL
                SELECT cliente_id, created_at AS fecha FROM movimientos_clientes
                WHERE negocio_id = p_negocio_id AND eliminado = false
            ) t
            GROUP BY cliente_id
        )
        SELECT
            p_negocio_id,
            cl.id,
            COALESCE(vc.numero_ventas, 0),
            COALESCE(fc.numero_fiados, 0),
            COALESCE(vc.total_ventas, 0),
            COALESCE(fc.total_fiados, 0),
            COALESCE(fc.total_pagos, 0),
            cl.saldo,
            -- Umbrales de partida (S/500 riesgo, S/200 moderado) — punto de
            -- inicio razonable para una bodega, ajustable a futuro por
            -- negocio si hace falta (no hay ese campo configurable todavía).
            CASE
                WHEN cl.saldo > 500 THEN 'RIESGO'
                WHEN cl.saldo > 200 THEN 'MODERADO'
                ELSE 'NORMAL'
            END,
            ua.ultima,
            now()
        FROM clientes cl
        LEFT JOIN ventas_cliente vc ON vc.cliente_id = cl.id
        LEFT JOIN fiados_cliente fc ON fc.cliente_id = cl.id
        LEFT JOIN ultima_actividad ua ON ua.cliente_id = cl.id
        WHERE cl.negocio_id = p_negocio_id AND cl.estado = 'ACTIVO';
    END;
    $$;
    """,

    # ── 6. Resumen financiero mensual — ventana p_meses (default 12) ───────
    # utilidad_bruta solo sobre ventas al CONTADO (ingreso + su costo en la
    # misma fila) — los cobros de fiado se muestran aparte como línea de
    # caja, mezclarlos sin su costo correspondiente inflaría el margen.
    """
    CREATE OR REPLACE PROCEDURE sp_refrescar_reporte_financiero_mensual(
        p_negocio_id uuid, p_meses int DEFAULT 12
    )
    LANGUAGE plpgsql AS $$
    DECLARE
        v_desde timestamptz;
    BEGIN
        v_desde := DATE_TRUNC('month', CURRENT_DATE) - (p_meses || ' months')::interval;

        DELETE FROM reporte_financiero_mensual WHERE negocio_id = p_negocio_id;

        INSERT INTO reporte_financiero_mensual (
            negocio_id, mes, ingresos_ventas_contado, ingresos_cobros_fiado,
            costo_bienes_vendidos, utilidad_bruta, margen_bruto_pct,
            cantidad_transacciones, actualizado_at
        )
        WITH ventas_mes AS (
            SELECT DATE_TRUNC('month', v.created_at)::date AS mes,
                COUNT(*) AS cantidad_transacciones,
                SUM(v.total) AS ingresos_contado
            FROM ventas v
            WHERE v.negocio_id = p_negocio_id AND v.estado = 'ACTIVA'
              AND v.tipo_pago = 'CONTADO' AND v.created_at >= v_desde
            GROUP BY DATE_TRUNC('month', v.created_at)
        ),
        costo_mes AS (
            SELECT DATE_TRUNC('month', v.created_at)::date AS mes,
                SUM(dv.cantidad * dv.costo_unitario) AS costo_total
            FROM detalles_venta dv
            INNER JOIN ventas v ON v.id = dv.venta_id
            WHERE dv.negocio_id = p_negocio_id AND v.estado = 'ACTIVA'
              AND v.tipo_pago = 'CONTADO' AND v.created_at >= v_desde
            GROUP BY DATE_TRUNC('month', v.created_at)
        ),
        cobros_mes AS (
            SELECT DATE_TRUNC('month', mc.created_at)::date AS mes,
                SUM(mc.monto) AS cobros_fiado
            FROM movimientos_clientes mc
            WHERE mc.negocio_id = p_negocio_id AND mc.eliminado = false
              AND mc.tipo = 'PAGO' AND mc.created_at >= v_desde
            GROUP BY DATE_TRUNC('month', mc.created_at)
        ),
        meses_relevantes AS (
            SELECT mes FROM ventas_mes
            UNION
            SELECT mes FROM cobros_mes
        )
        SELECT
            p_negocio_id,
            mr.mes,
            COALESCE(vm.ingresos_contado, 0),
            COALESCE(cb.cobros_fiado, 0),
            COALESCE(cm.costo_total, 0),
            COALESCE(vm.ingresos_contado, 0) - COALESCE(cm.costo_total, 0),
            CASE WHEN COALESCE(vm.ingresos_contado, 0) > 0
                 THEN ROUND(((COALESCE(vm.ingresos_contado, 0) - COALESCE(cm.costo_total, 0)) * 100.0)
                            / vm.ingresos_contado, 2)
                 ELSE NULL END,
            COALESCE(vm.cantidad_transacciones, 0),
            now()
        FROM meses_relevantes mr
        LEFT JOIN ventas_mes vm ON vm.mes = mr.mes
        LEFT JOIN costo_mes cm ON cm.mes = mr.mes
        LEFT JOIN cobros_mes cb ON cb.mes = mr.mes;
    END;
    $$;
    """,

    # ── 7. Orquestador — refresca los 6 reportes de un negocio de una vez ──
    """
    CREATE OR REPLACE PROCEDURE sp_refrescar_reportes_negocio(p_negocio_id uuid)
    LANGUAGE plpgsql AS $$
    BEGIN
        CALL sp_refrescar_reporte_ventas_diario(p_negocio_id, 90);
        CALL sp_refrescar_reporte_ventas_hora(p_negocio_id, 30);
        CALL sp_refrescar_reporte_ventas_dia_semana(p_negocio_id, 4);
        CALL sp_refrescar_reporte_producto_resumen(p_negocio_id, 30);
        CALL sp_refrescar_reporte_cliente_resumen(p_negocio_id, 90);
        CALL sp_refrescar_reporte_financiero_mensual(p_negocio_id, 12);
    END;
    $$;
    """,
]

# Firma completa (nombre + tipos de parámetros) para el DROP — Postgres solo
# permite omitir la lista de argumentos cuando el nombre no es ambiguo en
# absolutamente ningún caso; para no depender de eso, se listan explícitas.
PROCEDURE_SIGNATURES = [
    "sp_refrescar_reportes_negocio(uuid)",
    "sp_refrescar_reporte_financiero_mensual(uuid, int)",
    "sp_refrescar_reporte_cliente_resumen(uuid, int)",
    "sp_refrescar_reporte_producto_resumen(uuid, int)",
    "sp_refrescar_reporte_ventas_dia_semana(uuid, int)",
    "sp_refrescar_reporte_ventas_hora(uuid, int)",
    "sp_refrescar_reporte_ventas_diario(uuid, int)",
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    if not inspector.has_table("reporte_ventas_diario"):
        op.create_table(
            "reporte_ventas_diario",
            sa.Column("negocio_id", sa.UUID(), sa.ForeignKey("negocios.id"), primary_key=True),
            sa.Column("fecha", sa.Date(), primary_key=True),
            sa.Column("cantidad_transacciones", sa.Integer(), server_default="0"),
            sa.Column("venta_total", sa.Numeric(12, 2), server_default="0"),
            sa.Column("ticket_promedio", sa.Numeric(12, 2), server_default="0"),
            sa.Column("venta_efectivo", sa.Numeric(12, 2), server_default="0"),
            sa.Column("venta_yape_plin", sa.Numeric(12, 2), server_default="0"),
            sa.Column("venta_tarjeta", sa.Numeric(12, 2), server_default="0"),
            sa.Column("venta_mixto", sa.Numeric(12, 2), server_default="0"),
            sa.Column("actualizado_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )

    if not inspector.has_table("reporte_ventas_hora"):
        op.create_table(
            "reporte_ventas_hora",
            sa.Column("negocio_id", sa.UUID(), sa.ForeignKey("negocios.id"), primary_key=True),
            sa.Column("hora", sa.SmallInteger(), primary_key=True),
            sa.Column("cantidad_transacciones", sa.Integer(), server_default="0"),
            sa.Column("venta_total", sa.Numeric(12, 2), server_default="0"),
            sa.Column("ticket_promedio", sa.Numeric(12, 2), server_default="0"),
            sa.Column("porcentaje_transacciones", sa.Numeric(5, 2), server_default="0"),
            sa.Column("actualizado_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )

    if not inspector.has_table("reporte_ventas_dia_semana"):
        op.create_table(
            "reporte_ventas_dia_semana",
            sa.Column("negocio_id", sa.UUID(), sa.ForeignKey("negocios.id"), primary_key=True),
            sa.Column("dia_semana", sa.SmallInteger(), primary_key=True),
            sa.Column("cantidad_transacciones", sa.Integer(), server_default="0"),
            sa.Column("venta_total", sa.Numeric(12, 2), server_default="0"),
            sa.Column("ticket_promedio", sa.Numeric(12, 2), server_default="0"),
            sa.Column("porcentaje_transacciones", sa.Numeric(5, 2), server_default="0"),
            sa.Column("actualizado_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )

    if not inspector.has_table("reporte_producto_resumen"):
        op.create_table(
            "reporte_producto_resumen",
            sa.Column("negocio_id", sa.UUID(), sa.ForeignKey("negocios.id"), primary_key=True),
            sa.Column("producto_id", sa.UUID(), sa.ForeignKey("productos.id"), primary_key=True),
            sa.Column("unidades_vendidas", sa.Numeric(12, 3), server_default="0"),
            sa.Column("numero_transacciones", sa.Integer(), server_default="0"),
            sa.Column("ingresos", sa.Numeric(12, 2), server_default="0"),
            sa.Column("costo_total", sa.Numeric(12, 2), server_default="0"),
            sa.Column("utilidad", sa.Numeric(12, 2), server_default="0"),
            sa.Column("margen_pct", sa.Numeric(6, 2), nullable=True),
            sa.Column("porcentaje_ventas_negocio", sa.Numeric(6, 2), nullable=True),
            sa.Column("clasificacion_abc", sa.String(1), nullable=True),
            sa.Column("stock_actual", sa.Float(), nullable=True),
            sa.Column("stock_minimo", sa.Float(), nullable=True),
            sa.Column("estado_stock", sa.String(10), nullable=True),
            sa.Column("dias_sin_venta", sa.Integer(), nullable=True),
            sa.Column("rotacion", sa.Numeric(8, 2), nullable=True),
            sa.Column("velocidad_rotacion", sa.String(10), nullable=True),
            sa.Column("venta_promedio_diaria", sa.Numeric(10, 3), nullable=True),
            sa.Column("cantidad_sugerida_reorden", sa.Numeric(10, 2), nullable=True),
            sa.Column("inversion_sugerida", sa.Numeric(12, 2), nullable=True),
            sa.Column("accion_recomendada", sa.String(10), nullable=True),
            sa.Column("actualizado_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )

    if not inspector.has_table("reporte_cliente_resumen"):
        op.create_table(
            "reporte_cliente_resumen",
            sa.Column("negocio_id", sa.UUID(), sa.ForeignKey("negocios.id"), primary_key=True),
            sa.Column("cliente_id", sa.UUID(), sa.ForeignKey("clientes.id"), primary_key=True),
            sa.Column("numero_ventas_contado", sa.Integer(), server_default="0"),
            sa.Column("numero_fiados", sa.Integer(), server_default="0"),
            sa.Column("total_ventas_contado", sa.Numeric(12, 2), server_default="0"),
            sa.Column("total_fiados", sa.Numeric(12, 2), server_default="0"),
            sa.Column("total_pagos", sa.Numeric(12, 2), server_default="0"),
            sa.Column("deuda_actual", sa.Numeric(12, 2), server_default="0"),
            sa.Column("estado_credito", sa.String(10), nullable=True),
            sa.Column("ultima_transaccion", sa.DateTime(timezone=True), nullable=True),
            sa.Column("actualizado_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )

    if not inspector.has_table("reporte_financiero_mensual"):
        op.create_table(
            "reporte_financiero_mensual",
            sa.Column("negocio_id", sa.UUID(), sa.ForeignKey("negocios.id"), primary_key=True),
            sa.Column("mes", sa.Date(), primary_key=True),
            sa.Column("ingresos_ventas_contado", sa.Numeric(12, 2), server_default="0"),
            sa.Column("ingresos_cobros_fiado", sa.Numeric(12, 2), server_default="0"),
            sa.Column("costo_bienes_vendidos", sa.Numeric(12, 2), server_default="0"),
            sa.Column("utilidad_bruta", sa.Numeric(12, 2), server_default="0"),
            sa.Column("margen_bruto_pct", sa.Numeric(6, 2), nullable=True),
            sa.Column("cantidad_transacciones", sa.Integer(), server_default="0"),
            sa.Column("actualizado_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )

    # CREATE OR REPLACE PROCEDURE ya es idempotente por diseño.
    for sql in PROCEDURES:
        op.execute(sql)


def downgrade() -> None:
    for firma in PROCEDURE_SIGNATURES:
        op.execute(f"DROP PROCEDURE IF EXISTS {firma};")

    for tabla in [
        "reporte_financiero_mensual",
        "reporte_cliente_resumen",
        "reporte_producto_resumen",
        "reporte_ventas_dia_semana",
        "reporte_ventas_hora",
        "reporte_ventas_diario",
    ]:
        op.drop_table(tabla)
