"""[v2] fecha de eliminación programada del negocio (política de Google Play)

[APRENDE] Google Play exige que una app que permite crear cuentas permita
también eliminarlas (desde la app y desde una web). CaseritoAI usa un periodo
de gracia de 30 días: al pedirlo, el negocio se desactiva de inmediato y esta
columna guarda CUÁNDO se borrará definitivamente. El cron diario hace la
purga (app/services/cuenta_service.py). Mientras la fecha no llegue, el dueño
puede cancelar la eliminación.

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Compatible hacia atrás (regla del CHANGELOG v2): solo AGREGA una columna
    # nullable — el código v1 la ignora sin problema si hubiera rollback.
    columnas = {c['name'] for c in inspect(op.get_bind()).get_columns('negocios')}
    if 'eliminacion_programada_para' not in columnas:
        op.add_column('negocios', sa.Column('eliminacion_programada_para', sa.DateTime(timezone=True), nullable=True))
        op.create_index('ix_negocios_eliminacion_programada_para', 'negocios', ['eliminacion_programada_para'])


def downgrade() -> None:
    op.drop_index('ix_negocios_eliminacion_programada_para', table_name='negocios')
    op.drop_column('negocios', 'eliminacion_programada_para')
