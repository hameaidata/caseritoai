"""[v2.1] intento bloqueado por límite de dispositivos + control de alertas

Revision ID: 0013
Revises: 0012
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

_COLS = [
    ("intento_bloqueado_at", sa.DateTime(timezone=True)),
    ("intento_bloqueado_detalle", sa.String(200)),
    ("alerta_dispositivos_at", sa.DateTime(timezone=True)),
]


def upgrade() -> None:
    cols = {c["name"] for c in inspect(op.get_bind()).get_columns("configuracion_negocio")}
    for nombre, tipo in _COLS:
        if nombre not in cols:
            op.add_column("configuracion_negocio", sa.Column(nombre, tipo, nullable=True))


def downgrade() -> None:
    for nombre, _ in reversed(_COLS):
        op.drop_column("configuracion_negocio", nombre)
