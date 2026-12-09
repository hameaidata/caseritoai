"""[v2.1] Identificación fiscal obligatoria, única y por país

- negocios.pais (PE por defecto; PE, CL, BO, CO) y negocios.ruc hasta 20
  caracteres (RUC de Perú, RUT de Chile, NIT de Colombia o de Bolivia).
- Un mismo número solo puede pertenecer a un negocio dentro de su país
  (índice único ux_negocios_pais_ruc). Los negocios antiguos sin número siguen
  permitidos (NULL). Si ya hubiera números repetidos, la migración se detiene
  y los lista: hay que decidir a mano a qué negocio pertenece cada uno.

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0016'
down_revision = '0015'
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
    # Perú: solo dígitos (los RUC antiguos podían tener espacios o guiones)
    conn.execute(sa.text("update negocios set ruc = nullif(regexp_replace(ruc, '[^0-9]', '', 'g'), '') "
                         "where ruc is not null and pais = 'PE'"))
    repetidos = conn.execute(sa.text(
        "select pais, ruc, count(*) n from negocios where ruc is not null group by pais, ruc having count(*) > 1")).fetchall()
    if repetidos:
        lista = ", ".join(f"{r.pais} {r.ruc} ({r.n} negocios)" for r in repetidos)
        raise RuntimeError(f"Hay números fiscales repetidos en negocios: {lista}. Corrígelos y vuelve a desplegar.")
    op.execute("drop index if exists ux_negocios_ruc")
    op.execute("create unique index if not exists ux_negocios_pais_ruc on negocios (pais, ruc) where ruc is not null")


def downgrade() -> None:
    op.execute("drop index if exists ux_negocios_pais_ruc")
    op.execute("alter table negocios drop constraint if exists ck_negocios_pais")
    op.drop_column("negocios", "pais")
