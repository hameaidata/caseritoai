"""[v2.1] País del negocio (PE, CL, BO, CO) y número fiscal único por país

La 0016 ya se aplicó en producción con el índice ux_negocios_ruc (solo ruc);
esta migración agrega negocios.pais (PE por defecto), amplía ruc a 20
caracteres (RUT de Chile y NIT de Colombia se guardan con "-DV") y cambia el
índice único a (pais, ruc). Idempotente.

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    cols = {c["name"] for c in inspect(conn).get_columns("negocios")}
    if "pais" not in cols:
        op.add_column("negocios", sa.Column("pais", sa.String(2), nullable=False, server_default="PE"))
    op.alter_column("negocios", "ruc", type_=sa.String(20), existing_nullable=True)
    op.execute("alter table negocios drop constraint if exists ck_negocios_pais")
    op.execute("alter table negocios add constraint ck_negocios_pais check (pais in ('PE', 'CL', 'BO', 'CO'))")
    op.execute("create unique index if not exists ux_negocios_pais_ruc on negocios (pais, ruc) where ruc is not null")
    op.execute("drop index if exists ux_negocios_ruc")


def downgrade() -> None:
    op.execute("drop index if exists ux_negocios_pais_ruc")
    op.execute("alter table negocios drop constraint if exists ck_negocios_pais")
    op.drop_column("negocios", "pais")
