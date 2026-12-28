"""[v2.3] Enlaces de pago fuera de la app (política de pagos de Google Play).

- enlaces_pago: token (solo su hash), negocio, vence, de un solo uso.

Revision ID: 0027
Revises: 0026
"""
from alembic import op

revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""create table if not exists enlaces_pago (
        id uuid primary key,
        negocio_id uuid not null references negocios(id),
        token_hash varchar(64) not null unique,
        origen varchar(20) not null default 'panel',
        expira_en timestamptz not null,
        usado_en timestamptz,
        culqi_charge_id varchar(100),
        created_at timestamptz not null default now())""")
    op.execute("create index if not exists ix_enlaces_pago_negocio_id on enlaces_pago (negocio_id)")


def downgrade():
    op.execute("drop table if exists enlaces_pago")
