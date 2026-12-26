"""[v2.2] Cobro de fiados con método de pago y pago dividido (igual que en ventas)

- movimientos_clientes.metodo_pago: EFECTIVO, YAPE, PLIN, IZIPAY o TARJETA en cada PAGO
  (vacío en los fiados y en los cobros anteriores a este cambio).
- movimientos_clientes.referencia: n.º de operación de Yape/Plin/tarjeta (opcional).
- movimientos_clientes.grupo_pago: las partes de un mismo cobro dividido comparten este id.

Revision ID: 0022
Revises: 0021
"""
from alembic import op
from sqlalchemy import inspect

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade():
    # Idempotente: la migración 0000 crea las tablas con create_all
    cols = {c["name"] for c in inspect(op.get_bind()).get_columns("movimientos_clientes")}
    if "metodo_pago" not in cols:
        op.execute("alter table movimientos_clientes add column metodo_pago varchar(20)")
    if "referencia" not in cols:
        op.execute("alter table movimientos_clientes add column referencia varchar(60)")
    if "grupo_pago" not in cols:
        op.execute("alter table movimientos_clientes add column grupo_pago uuid")
    op.execute("create index if not exists ix_movimientos_clientes_grupo_pago on movimientos_clientes (grupo_pago)")


def downgrade():
    op.execute("drop index if exists ix_movimientos_clientes_grupo_pago")
    for col in ("grupo_pago", "referencia", "metodo_pago"):
        op.execute(f"alter table movimientos_clientes drop column if exists {col}")
