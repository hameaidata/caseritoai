"""add qr fields and tokens recuperacion

Revision ID: 0001
Revises: 0000
Create Date: 2026-06-30

Cambios:
  1. configuracion_negocio: yape_qr_base64, plin_qr_base64 (Text, nullable)
  2. tokens_recuperacion: tabla nueva para recuperación de contraseña admin
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers
revision = '0001'
down_revision = '0000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    # ── 1. Campos QR en configuracion_negocio ─────────────────────────────────
    # Idempotente: en algunos entornos `create_all` ya creó la tabla configuracion_negocio
    # (sin estas columnas nuevas) o `create_all` pudo haber corrido después de que el
    # modelo ya las incluía. Solo añadimos las columnas que falten.
    columnas_existentes = {
        c['name'] for c in inspector.get_columns('configuracion_negocio')
    }
    if 'yape_qr_base64' not in columnas_existentes:
        op.add_column(
            'configuracion_negocio',
            sa.Column('yape_qr_base64', sa.Text(), nullable=True),
        )
    if 'plin_qr_base64' not in columnas_existentes:
        op.add_column(
            'configuracion_negocio',
            sa.Column('plin_qr_base64', sa.Text(), nullable=True),
        )

    # ── 2. Tabla tokens_recuperacion ──────────────────────────────────────────
    # Idempotente: `create_all` en app/main.py puede haberla creado ya (junto con
    # sus índices), ya que el modelo TokenRecuperacion se importa desde el arranque.
    if not inspector.has_table('tokens_recuperacion'):
        op.create_table(
            'tokens_recuperacion',
            sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
            sa.Column('usuario_id', sa.UUID(), nullable=False),
            sa.Column('negocio_id', sa.UUID(), nullable=False),
            sa.Column('codigo_hash', sa.String(length=64), nullable=False),
            sa.Column('usado', sa.Boolean(), server_default=sa.text('false'), nullable=False),
            sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.ForeignKeyConstraint(['negocio_id'], ['negocios.id']),
            sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
            sa.PrimaryKeyConstraint('id'),
        )

    indices_existentes = {
        ix['name'] for ix in inspector.get_indexes('tokens_recuperacion')
    } if inspector.has_table('tokens_recuperacion') else set()

    if 'ix_tokens_recuperacion_codigo_hash' not in indices_existentes:
        op.create_index('ix_tokens_recuperacion_codigo_hash', 'tokens_recuperacion', ['codigo_hash'])
    if 'ix_tokens_recuperacion_negocio_id' not in indices_existentes:
        op.create_index('ix_tokens_recuperacion_negocio_id', 'tokens_recuperacion', ['negocio_id'])
    if 'ix_tokens_recuperacion_usuario_id' not in indices_existentes:
        op.create_index('ix_tokens_recuperacion_usuario_id', 'tokens_recuperacion', ['usuario_id'])
    if 'ix_tokens_rec_usuario_usado' not in indices_existentes:
        op.create_index(
            'ix_tokens_rec_usuario_usado',
            'tokens_recuperacion',
            ['usuario_id', 'usado'],
        )


def downgrade() -> None:
    op.drop_table('tokens_recuperacion')
    op.drop_column('configuracion_negocio', 'plin_qr_base64')
    op.drop_column('configuracion_negocio', 'yape_qr_base64')
