"""agrega tracking de solicitudes de contacto (pago manual) a suscripciones

Revision ID: 0007
Revises: 0006
Create Date: 2026-07-14

Cambios:
  1. suscripciones: solicitud_contacto_fecha (DateTime nullable) y
     solicitud_contacto_dispositivos (Integer nullable) — mientras Culqi
     esta pausado, POST /suscripcion/solicitar-contacto solo mandaba un
     correo y no quedaba nada en la BD. Con esto, el panel de desarrollador
     (GET /suscripcion/admin/negocios) puede mostrar "este negocio pidio
     el plan de N dispositivos hace X dias" para que el desarrollador lo
     confirme manualmente (Yape/transferencia) desde la app, sin depender
     solo del correo.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers
revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    columnas_existentes = {
        c['name'] for c in inspector.get_columns('suscripciones')
    }
    if 'solicitud_contacto_fecha' not in columnas_existentes:
        op.add_column(
            'suscripciones',
            sa.Column('solicitud_contacto_fecha', sa.DateTime(timezone=True), nullable=True),
        )
    if 'solicitud_contacto_dispositivos' not in columnas_existentes:
        op.add_column(
            'suscripciones',
            sa.Column('solicitud_contacto_dispositivos', sa.Integer(), nullable=True),
        )


def downgrade() -> None:
    op.drop_column('suscripciones', 'solicitud_contacto_dispositivos')
    op.drop_column('suscripciones', 'solicitud_contacto_fecha')
