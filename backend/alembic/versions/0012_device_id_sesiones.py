"""[v2.1] identificador del dispositivo en cada sesión

[APRENDE] El plan limita DISPOSITIVOS, no sesiones. Sin saber qué teléfono
abrió cada sesión, el mismo celular que inicia sesión 3 veces (tras una
actualización, un cierre de sesión sin internet...) ocupaba 3 cupos. Con
device_id, una nueva sesión del mismo teléfono REEMPLAZA a la anterior.

Revision ID: 0012
Revises: 0011
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("sesiones_usuario")}
    if "device_id" not in cols:
        op.add_column("sesiones_usuario", sa.Column("device_id", sa.String(64), nullable=True))
    indices = {i["name"] for i in insp.get_indexes("sesiones_usuario")}
    if "ix_sesiones_negocio_device" not in indices:
        op.create_index("ix_sesiones_negocio_device", "sesiones_usuario", ["negocio_id", "device_id"])


def downgrade() -> None:
    op.drop_index("ix_sesiones_negocio_device", table_name="sesiones_usuario")
    op.drop_column("sesiones_usuario", "device_id")
