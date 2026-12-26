"""[v2.2] Prueba gratuita: 7 días, voz con tope de minutos y +7 días de premio por uso

- configuracion_sistema: trial_minutos_voz (60), trial_bonus_dias (7),
  trial_bonus_ventas (20), trial_bonus_productos (10). trial_days pasa a 7.
- suscripciones.trial_bonus_aplicado: el premio se da una sola vez.
- Las pruebas en curso con menos de 7 días pasan a 7 (nadie pierde días).

Revision ID: 0024
Revises: 0023
"""
from alembic import op
from sqlalchemy import inspect

revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade():
    insp = inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("configuracion_sistema")}
    for col, defecto in (("trial_minutos_voz", 60), ("trial_bonus_dias", 7),
                         ("trial_bonus_ventas", 20), ("trial_bonus_productos", 10)):
        if col not in cols:
            op.execute(f"alter table configuracion_sistema add column {col} integer not null default {defecto}")
    cols_s = {c["name"] for c in insp.get_columns("suscripciones")}
    if "trial_bonus_aplicado" not in cols_s:
        op.execute("alter table suscripciones add column trial_bonus_aplicado boolean not null default false")
    op.execute("update configuracion_sistema set trial_days = 7")
    op.execute("update suscripciones set trial_dias = 7 where estado = 'TRIAL' and trial_dias < 7")


def downgrade():
    op.execute("alter table suscripciones drop column if exists trial_bonus_aplicado")
    for col in ("trial_bonus_productos", "trial_bonus_ventas", "trial_bonus_dias", "trial_minutos_voz"):
        op.execute(f"alter table configuracion_sistema drop column if exists {col}")
