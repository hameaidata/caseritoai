"""[v2.1] RUC único por negocio

Un RUC solo puede pertenecer a un negocio de CaseritoAI (el registro ahora lo
pide obligatorio). Los negocios antiguos sin RUC siguen permitidos (NULL).
Si ya hubiera RUC repetidos, la migración se detiene y los lista: hay que
decidir a mano a qué negocio pertenece cada uno.

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("update negocios set ruc = nullif(regexp_replace(ruc, '[^0-9]', '', 'g'), '') where ruc is not null"))
    repetidos = conn.execute(sa.text(
        "select ruc, count(*) n from negocios where ruc is not null group by ruc having count(*) > 1")).fetchall()
    if repetidos:
        lista = ", ".join(f"{r.ruc} ({r.n} negocios)" for r in repetidos)
        raise RuntimeError(f"Hay RUC repetidos en negocios: {lista}. Corrígelos y vuelve a desplegar.")
    op.execute("create unique index if not exists ux_negocios_ruc on negocios (ruc) where ruc is not null")


def downgrade() -> None:
    op.execute("drop index if exists ux_negocios_ruc")
