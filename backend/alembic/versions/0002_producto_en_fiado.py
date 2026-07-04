"""producto_id y cantidad en movimientos_clientes

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-01

Cambios:
  1. movimientos_clientes: producto_id (FK productos, nullable), cantidad (nullable)
     Permite vincular un FIADO a un producto real del inventario para poder
     descontar stock automáticamente. Nullable porque un fiado puede no
     corresponder a ningún producto en inventario (no debe bloquear el registro).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    columnas_existentes = {
        c['name'] for c in inspector.get_columns('movimientos_clientes')
    }
    if 'producto_id' not in columnas_existentes:
        op.add_column(
            'movimientos_clientes',
            sa.Column('producto_id', sa.UUID(), nullable=True),
        )
        op.create_foreign_key(
            'fk_movimientos_clientes_producto_id',
            'movimientos_clientes', 'productos',
            ['producto_id'], ['id'],
        )
    if 'cantidad' not in columnas_existentes:
        op.add_column(
            'movimientos_clientes',
            sa.Column('cantidad', sa.Numeric(12, 3), nullable=True),
        )


def downgrade() -> None:
    op.drop_column('movimientos_clientes', 'cantidad')
    op.drop_constraint('fk_movimientos_clientes_producto_id', 'movimientos_clientes', type_='foreignkey')
    op.drop_column('movimientos_clientes', 'producto_id')
