"""columnas IGV en movimientos_proveedores

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-01

Cambios:
  1. movimientos_proveedores: tiene_igv, subtotal_sin_igv, monto_igv,
     numero_comprobante. Estas columnas ya existían en el modelo
     MovimientoProveedor pero nunca se migraron a la base de datos real
     (la tabla se había creado antes con `create_all`, que no altera tablas
     existentes) — causaba "column ... does not exist" al leer el historial
     de movimientos de cualquier proveedor.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers
revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    columnas_existentes = {
        c['name'] for c in inspector.get_columns('movimientos_proveedores')
    }

    if 'tiene_igv' not in columnas_existentes:
        op.add_column(
            'movimientos_proveedores',
            sa.Column('tiene_igv', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        )
    if 'subtotal_sin_igv' not in columnas_existentes:
        op.add_column(
            'movimientos_proveedores',
            sa.Column('subtotal_sin_igv', sa.Numeric(12, 2), nullable=True),
        )
    if 'monto_igv' not in columnas_existentes:
        op.add_column(
            'movimientos_proveedores',
            sa.Column('monto_igv', sa.Numeric(12, 2), nullable=True),
        )
    if 'numero_comprobante' not in columnas_existentes:
        op.add_column(
            'movimientos_proveedores',
            sa.Column('numero_comprobante', sa.String(50), nullable=True),
        )


def downgrade() -> None:
    op.drop_column('movimientos_proveedores', 'numero_comprobante')
    op.drop_column('movimientos_proveedores', 'monto_igv')
    op.drop_column('movimientos_proveedores', 'subtotal_sin_igv')
    op.drop_column('movimientos_proveedores', 'tiene_igv')
