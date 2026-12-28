"""[v2.3] Enlaces de pago: bloqueo de cobro en curso (evita cobros dobles desde dos pestañas).

Revision ID: 0028
Revises: 0027
"""
from alembic import op

revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("alter table enlaces_pago add column if not exists cobro_en_curso_hasta timestamptz")
    op.execute("alter table enlaces_pago add column if not exists cobro_culqi_token varchar(200)")


def downgrade():
    op.execute("alter table enlaces_pago drop column if exists cobro_culqi_token")
    op.execute("alter table enlaces_pago drop column if exists cobro_en_curso_hasta")
