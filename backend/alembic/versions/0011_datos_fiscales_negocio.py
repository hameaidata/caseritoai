"""[v2.1] datos fiscales del negocio para los reportes contables

[APRENDE] Los reportes para el contador (registro de ventas, registro de
compras, estado de resultados...) deben identificar al contribuyente: RUC y
domicilio fiscal. El régimen tributario decide si el registro de ventas
desagrega IGV: un negocio en el Nuevo RUS (NRUS) no cobra ni declara IGV,
mientras que en RER, MYPE Tributario o Régimen General sí.

Revision ID: 0011
Revises: 0010
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in inspect(op.get_bind()).get_columns("negocios")}
    if "ruc" not in cols:
        op.add_column("negocios", sa.Column("ruc", sa.String(11), nullable=True))
    if "direccion" not in cols:
        op.add_column("negocios", sa.Column("direccion", sa.String(200), nullable=True))
    if "regimen_tributario" not in cols:
        op.add_column("negocios", sa.Column("regimen_tributario", sa.String(10), nullable=True))


def downgrade() -> None:
    for c in ("regimen_tributario", "direccion", "ruc"):
        op.drop_column("negocios", c)
