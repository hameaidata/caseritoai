"""[v2.1] contador de intentos fallidos en los códigos de recuperación

[APRENDE] El código de recuperación tiene 6 dígitos (1.000.000 combinaciones)
y vale 15 minutos. Sin un tope de intentos, quien conozca el correo de un dueño
podría probar códigos en bucle hasta acertar y tomar la cuenta. Con esta
columna, cada intento fallido suma 1 y al llegar a 5 el código se invalida:
la probabilidad de acertar baja a 5 en 1.000.000.

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in inspect(op.get_bind()).get_columns("tokens_recuperacion")}
    if "intentos" not in cols:  # idempotente, como las demás migraciones v2
        op.add_column("tokens_recuperacion",
                      sa.Column("intentos", sa.Integer(), nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    op.drop_column("tokens_recuperacion", "intentos")
