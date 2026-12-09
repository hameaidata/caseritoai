"""[v2.2] Compras sincronizadas con el inventario y precios de venta controlados

- productos.precio_pendiente: producto creado desde una compra sin precio de
  venta → no se puede vender hasta que el administrador le ponga precio.
- historial_precios: cada cambio de precio (compra, Excel o manual).
- detalles_compra.destino: INVENTARIO | NUEVO | YA_INGRESADO | NO_INVENTARIO | PENDIENTE.
- movimientos_proveedores.inventario_estado (compras): COMPLETO | PENDIENTE | NO_APLICA.
- configuracion_negocio: alerta de venta a pérdida, productos nuevos
  (BLOQUEADOS / PREGUNTAR) y pedir precio en la revisión.

Datos existentes: líneas con producto = INVENTARIO, sin producto = PENDIENTE.
Compras sin productos de los últimos 30 días quedan PENDIENTE (para completarlas);
las más antiguas, NO_APLICA (no llenan la bandeja con historia). Ningún producto
existente se bloquea. Idempotente.

Revision ID: 0019
Revises: 0018
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql as pg

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None

UUID = pg.UUID(as_uuid=True)


def _agregar(tabla, *columnas):
    existentes = {c["name"] for c in inspect(op.get_bind()).get_columns(tabla)}
    for c in columnas:
        if c.name not in existentes:
            op.add_column(tabla, c)


def upgrade() -> None:
    _agregar("productos", sa.Column("precio_pendiente", sa.Boolean(), nullable=False, server_default=sa.false()))
    _agregar("detalles_compra", sa.Column("destino", sa.String(15), nullable=True))
    _agregar("movimientos_proveedores", sa.Column("inventario_estado", sa.String(10), nullable=True))
    _agregar("configuracion_negocio",
             sa.Column("compras_alerta_perdida", sa.Boolean(), nullable=False, server_default=sa.true()),
             sa.Column("compras_productos_nuevos", sa.String(10), nullable=False, server_default="BLOQUEADOS"),
             sa.Column("compras_pedir_precio", sa.Boolean(), nullable=False, server_default=sa.true()))
    if not inspect(op.get_bind()).has_table("historial_precios"):
        op.create_table(
            "historial_precios",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("negocio_id", UUID, sa.ForeignKey("negocios.id"), nullable=False),
            sa.Column("producto_id", UUID, sa.ForeignKey("productos.id"), nullable=False),
            sa.Column("usuario_id", UUID, sa.ForeignKey("usuarios.id"), nullable=True),
            sa.Column("compra_id", UUID, sa.ForeignKey("movimientos_proveedores.id"), nullable=True),
            sa.Column("precio_anterior", sa.Numeric(12, 2), nullable=False),
            sa.Column("precio_nuevo", sa.Numeric(12, 2), nullable=False),
            sa.Column("costo_unitario", sa.Numeric(12, 4), nullable=True),
            sa.Column("origen", sa.String(10), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.execute("create index if not exists ix_historial_precios_negocio_id on historial_precios (negocio_id)")
    op.execute("create index if not exists ix_historial_precios_producto_id on historial_precios (producto_id)")

    op.execute("update detalles_compra set destino = case when producto_id is null then 'PENDIENTE' else 'INVENTARIO' end "
               "where destino is null")
    op.execute("""
        update movimientos_proveedores m set inventario_estado = case
            when exists (select 1 from detalles_compra d where d.movimiento_id = m.id and d.destino = 'PENDIENTE') then 'PENDIENTE'
            when exists (select 1 from detalles_compra d where d.movimiento_id = m.id) then 'COMPLETO'
            when m.created_at >= now() - interval '30 days' then 'PENDIENTE'
            else 'NO_APLICA' end
        where m.tipo = 'COMPRA' and m.inventario_estado is null""")
    op.execute("create index if not exists ix_compras_inventario_pendiente on movimientos_proveedores (negocio_id) "
               "where tipo = 'COMPRA' and inventario_estado = 'PENDIENTE' and eliminado = false")
    op.execute("create index if not exists ix_productos_precio_pendiente on productos (negocio_id) "
               "where precio_pendiente = true")


def downgrade() -> None:
    op.execute("drop index if exists ix_productos_precio_pendiente")
    op.execute("drop index if exists ix_compras_inventario_pendiente")
    op.drop_table("historial_precios")
