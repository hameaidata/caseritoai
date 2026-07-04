"""flags de recordatorio de vencimiento en suscripciones

Revision ID: 0005
Revises: 0004
Create Date: 2026-07-02

Cambios:
  1. suscripciones: recordatorio_2d_enviado, recordatorio_1d_enviado
     (Boolean, default false). Usadas por el job diario de vencimientos
     para no reenviar el mismo aviso si corre más de una vez el mismo día.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers
revision = '0005'
down_revision = '4263ee31efc0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    columnas_existentes = {
        c['name'] for c in inspector.get_columns('suscripciones')
    }
    if 'recordatorio_2d_enviado' not in columnas_existentes:
        op.add_column(
            'suscripciones',
            sa.Column('recordatorio_2d_enviado', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        )
    if 'recordatorio_1d_enviado' not in columnas_existentes:
        op.add_column(
            'suscripciones',
            sa.Column('recordatorio_1d_enviado', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        )


def downgrade() -> None:
    op.drop_column('suscripciones', 'recordatorio_1d_enviado')
    op.drop_column('suscripciones', 'recordatorio_2d_enviado')
