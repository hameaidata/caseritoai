"""
Tablas de reportes/analytics — snapshots agregados por negocio_id, llenadas
por los stored procedures de backend/alembic/versions/0008_reportes_dashboard.py
(prefijo sp_refrescar_reporte_*), NUNCA calculadas al vuelo en cada request.

Por qué tablas separadas y no vistas materializadas: Neon (Postgres serverless)
soporta MATERIALIZED VIEW, pero su REFRESH bloquea lecturas concurrentes salvo
que se declare CONCURRENTLY (que a su vez exige un índice único y no acepta
parámetros — no sirve para refrescar un solo negocio_id a la vez). Con tablas
normales, cada SP hace DELETE + INSERT SOLO de las filas de su negocio_id,
sin tocar ni bloquear las de otros negocios — coherente con el aislamiento
multi-tenant estricto del resto de la app (ver negocio_id en cada tabla
operativa, README.md §2/§9).

Todas las PK son compuestas (negocio_id, <dimensión>) — no llevan un id UUID
propio porque cada fila es un agregado reproducible desde cero por el SP
correspondiente, no un registro con identidad propia que haya que referenciar
desde otra tabla.
"""
import uuid
from datetime import datetime, date
from sqlalchemy import (
    Date, DateTime, ForeignKey, Numeric, Float, Integer, SmallInteger,
    String, func,
)
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class ReporteVentasDiario(Base):
    """Una fila por (negocio, día) — ventana rodante de los últimos N días
    (ver p_dias en sp_refrescar_reporte_ventas_diario, default 90)."""
    __tablename__ = "reporte_ventas_diario"

    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, primary_key=True)

    cantidad_transacciones: Mapped[int] = mapped_column(Integer, default=0)
    venta_total: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    ticket_promedio: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    # Desglose por método de pago — agrupado en 4 baldes (no uno por
    # MetodoPago exacto) porque es lo que necesita el dashboard de §2 del
    # diseño (Efectivo / Yape-Plin / Tarjeta-Izipay / Mixto).
    venta_efectivo: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    venta_yape_plin: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    venta_tarjeta: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    venta_mixto: Mapped[float] = mapped_column(Numeric(12, 2), default=0)

    actualizado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReporteVentasHora(Base):
    """Una fila por (negocio, hora 0-23) — patrón de horas pico, ventana
    rodante de los últimos N días (default 30)."""
    __tablename__ = "reporte_ventas_hora"

    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), primary_key=True)
    hora: Mapped[int] = mapped_column(SmallInteger, primary_key=True)

    cantidad_transacciones: Mapped[int] = mapped_column(Integer, default=0)
    venta_total: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    ticket_promedio: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    porcentaje_transacciones: Mapped[float] = mapped_column(Numeric(5, 2), default=0)

    actualizado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReporteVentasDiaSemana(Base):
    """Una fila por (negocio, día de semana). dia_semana sigue EXTRACT(DOW)
    de Postgres: 0=domingo ... 6=sábado. Ventana rodante de últimas N semanas
    (default 4)."""
    __tablename__ = "reporte_ventas_dia_semana"

    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), primary_key=True)
    dia_semana: Mapped[int] = mapped_column(SmallInteger, primary_key=True)

    cantidad_transacciones: Mapped[int] = mapped_column(Integer, default=0)
    venta_total: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    ticket_promedio: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    porcentaje_transacciones: Mapped[float] = mapped_column(Numeric(5, 2), default=0)

    actualizado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReporteProductoResumen(Base):
    """Una fila por (negocio, producto) — incluye TODOS los productos activos
    del negocio, no solo los que vendieron en la ventana (necesario para
    detectar productos sin movimiento / dead stock). Ventana de ventas:
    últimos N días (default 30); stock/clasificación son del momento del
    refresco (snapshot, no histórico)."""
    __tablename__ = "reporte_producto_resumen"

    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), primary_key=True)
    producto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("productos.id"), primary_key=True)

    unidades_vendidas: Mapped[float] = mapped_column(Numeric(12, 3), default=0)
    numero_transacciones: Mapped[int] = mapped_column(Integer, default=0)
    ingresos: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    costo_total: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    utilidad: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    margen_pct: Mapped[float] = mapped_column(Numeric(6, 2), nullable=True)
    porcentaje_ventas_negocio: Mapped[float] = mapped_column(Numeric(6, 2), nullable=True)
    # 'A' | 'B' | 'C' — Pareto acumulado sobre venta_total del negocio en la
    # misma ventana (A hasta 80% acumulado, B hasta 95%, C el resto).
    clasificacion_abc: Mapped[str] = mapped_column(String(1), nullable=True)

    stock_actual: Mapped[float] = mapped_column(Float, nullable=True)
    stock_minimo: Mapped[float] = mapped_column(Float, nullable=True)
    # 'CRITICO' (stock < mínimo) | 'BAJO' (< 1.5x mínimo) | 'NORMAL'
    estado_stock: Mapped[str] = mapped_column(String(10), nullable=True)
    dias_sin_venta: Mapped[int] = mapped_column(Integer, nullable=True)

    rotacion: Mapped[float] = mapped_column(Numeric(8, 2), nullable=True)
    # 'Lenta' | 'Normal' | 'Rapida'
    velocidad_rotacion: Mapped[str] = mapped_column(String(10), nullable=True)
    venta_promedio_diaria: Mapped[float] = mapped_column(Numeric(10, 3), nullable=True)
    cantidad_sugerida_reorden: Mapped[float] = mapped_column(Numeric(10, 2), nullable=True)
    inversion_sugerida: Mapped[float] = mapped_column(Numeric(12, 2), nullable=True)
    # 'COMPRAR' | 'ESPERAR'
    accion_recomendada: Mapped[str] = mapped_column(String(10), nullable=True)

    actualizado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReporteClienteResumen(Base):
    """Una fila por (negocio, cliente) — incluye todo cliente ACTIVO del
    negocio. deuda_actual se copia directo de clientes.saldo (fuente de
    verdad ya mantenida en tiempo real por cada MovimientoCliente, ver
    cliente.py) en vez de recalcularse desde cero dentro de la ventana, para
    no perder deuda acumulada antes del inicio de la ventana."""
    __tablename__ = "reporte_cliente_resumen"

    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), primary_key=True)
    cliente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clientes.id"), primary_key=True)

    numero_ventas_contado: Mapped[int] = mapped_column(Integer, default=0)
    numero_fiados: Mapped[int] = mapped_column(Integer, default=0)
    total_ventas_contado: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    total_fiados: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    total_pagos: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    deuda_actual: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    # 'NORMAL' | 'MODERADO' | 'RIESGO' — umbrales sobre deuda_actual, ver
    # comentario en el SP (son un punto de partida, configurable a futuro).
    estado_credito: Mapped[str] = mapped_column(String(10), nullable=True)
    ultima_transaccion: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)

    actualizado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReporteFinancieroMensual(Base):
    """Una fila por (negocio, mes) — mes truncado al día 1. utilidad_bruta
    se calcula SOLO sobre ventas al contado (ingresos con su costo de venta
    correspondiente en la misma fila de detalle) — los cobros de fiado se
    muestran aparte como línea de caja, no se mezclan en el margen, porque
    mezclarlos sin su costo correspondiente inflaría el margen artificialmente
    (ver nota en el SP)."""
    __tablename__ = "reporte_financiero_mensual"

    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), primary_key=True)
    mes: Mapped[date] = mapped_column(Date, primary_key=True)

    ingresos_ventas_contado: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    ingresos_cobros_fiado: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    costo_bienes_vendidos: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    utilidad_bruta: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    margen_bruto_pct: Mapped[float] = mapped_column(Numeric(6, 2), nullable=True)
    cantidad_transacciones: Mapped[int] = mapped_column(Integer, default=0)

    actualizado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
