"""agrega es_superadmin a usuarios y activa la cuenta del desarrollador

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-12

Cambios:
  1. usuarios: es_superadmin (Boolean, default false). Distinto de
     es_admin (administrador de SU negocio) — es_superadmin es acceso de
     dueño de la plataforma CaseritoAI, controla quién puede ver/editar
     ConfiguracionSistema (claves de Culqi, fallback de OpenAI, precios).
  2. Activa es_superadmin=true solo para la cuenta del desarrollador
     (franklinhamer@gmail.com) — nadie más queda con este acceso.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers
revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

EMAIL_DESARROLLADOR = 'franklinhamer@gmail.com'


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    columnas_existentes = {
        c['name'] for c in inspector.get_columns('usuarios')
    }
    if 'es_superadmin' not in columnas_existentes:
        op.add_column(
            'usuarios',
            sa.Column('es_superadmin', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        )

    # Activa el acceso solo para la cuenta del desarrollador. Si esa cuenta
    # todavía no existe en esta base de datos (ej. entorno nuevo), el UPDATE
    # simplemente no afecta ninguna fila — no falla.
    op.execute(
        sa.text("UPDATE usuarios SET es_superadmin = true WHERE email = :email")
        .bindparams(email=EMAIL_DESARROLLADOR)
    )


def downgrade() -> None:
    op.drop_column('usuarios', 'es_superadmin')
