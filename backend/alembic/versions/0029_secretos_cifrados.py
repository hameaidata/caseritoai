"""[v2.3] Secretos cifrados en la BD: más espacio para el texto cifrado.

Un secreto cifrado ("enc:v1:" + Fernet) ocupa ~2 veces el original; una clave de
OpenAI (sk-proj-…, ~165 caracteres) ya no cabe en varchar(200). El cifrado de los
valores existentes lo hace el job diario (app/core/cifrado.py: cifrar_pendientes),
porque necesita la clave de la Lambda.

Revision ID: 0029
Revises: 0028
"""
from alembic import op

revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("alter table cuentas_culqi alter column secret_key type varchar(600)")
    op.execute("alter table configuracion_sistema alter column culqi_secret_key type varchar(600)")
    op.execute("alter table configuracion_sistema alter column openai_api_key type varchar(600)")
    op.execute("alter table configuracion_negocio alter column openai_api_key type varchar(600)")


def downgrade():
    pass   # no se acorta: podría cortar secretos ya cifrados
