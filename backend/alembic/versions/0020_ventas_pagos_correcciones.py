"""[v2.2] Ventas: pago dividido (con fiado parcial), correcciones y anulación con solicitud

- pagos_venta: cada parte del pago (EFECTIVO, YAPE, PLIN, IZIPAY, TARJETA, FIADO).
- cambios_venta: historial (correcciones, solicitudes de anulación, anulación).
- ventas: monto_fiado, corregida, datos de la solicitud y de la anulación.

Datos existentes: cada venta queda con un solo pago por su total (FIADO si fue a
crédito; si era MIXTO queda MIXTO porque no se sabe cómo se dividió). Idempotente.

Revision ID: 0020
Revises: 0019
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql as pg

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None

UUID = pg.UUID(as_uuid=True)


def _agregar(tabla, *columnas):
    existentes = {c["name"] for c in inspect(op.get_bind()).get_columns(tabla)}
    for c in columnas:
        if c.name not in existentes:
            op.add_column(tabla, c)


def upgrade() -> None:
    insp = inspect(op.get_bind())
    _agregar("ventas",
             sa.Column("monto_fiado", sa.Numeric(12, 2), nullable=False, server_default="0"),
             sa.Column("corregida", sa.Boolean(), nullable=False, server_default=sa.false()),
             sa.Column("anulacion_solicitada_at", sa.DateTime(timezone=True), nullable=True),
             sa.Column("anulacion_solicitada_por", UUID, sa.ForeignKey("usuarios.id"), nullable=True),
             sa.Column("anulacion_motivo", sa.String(300), nullable=True),
             sa.Column("anulada_por", UUID, sa.ForeignKey("usuarios.id"), nullable=True),
             sa.Column("anulada_at", sa.DateTime(timezone=True), nullable=True))
    if not insp.has_table("pagos_venta"):
        op.create_table(
            "pagos_venta",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("negocio_id", UUID, sa.ForeignKey("negocios.id"), nullable=False),
            sa.Column("venta_id", UUID, sa.ForeignKey("ventas.id"), nullable=False),
            sa.Column("metodo", sa.String(15), nullable=False),
            sa.Column("monto", sa.Numeric(12, 2), nullable=False),
            sa.Column("referencia", sa.String(50), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    if not insp.has_table("cambios_venta"):
        op.create_table(
            "cambios_venta",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("negocio_id", UUID, sa.ForeignKey("negocios.id"), nullable=False),
            sa.Column("venta_id", UUID, sa.ForeignKey("ventas.id"), nullable=False),
            sa.Column("usuario_id", UUID, sa.ForeignKey("usuarios.id"), nullable=True),
            sa.Column("tipo", sa.String(25), nullable=False),
            sa.Column("motivo", sa.String(300), nullable=True),
            sa.Column("antes", sa.Text(), nullable=True),
            sa.Column("despues", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    for t in ("pagos_venta", "cambios_venta"):
        op.execute(f"create index if not exists ix_{t}_negocio_id on {t} (negocio_id)")
        op.execute(f"create index if not exists ix_{t}_venta_id on {t} (venta_id)")
    op.execute("create index if not exists ix_ventas_anulacion_solicitada on ventas (negocio_id) "
               "where anulacion_solicitada_at is not null and estado = 'ACTIVA'")

    op.execute("""
        insert into pagos_venta (id, negocio_id, venta_id, metodo, monto)
        select gen_random_uuid(), v.negocio_id, v.id,
               case when v.tipo_pago = 'CREDITO' then 'FIADO' else coalesce(v.metodo_pago::text, 'EFECTIVO') end,
               v.total
        from ventas v
        where not exists (select 1 from pagos_venta p where p.venta_id = v.id)""")
    op.execute("update ventas set monto_fiado = total where tipo_pago = 'CREDITO' and monto_fiado = 0")


def downgrade() -> None:
    op.drop_table("cambios_venta")
    op.drop_table("pagos_venta")
