"""[v2.2] Recalcula el costo (USD) de los consumos de IA guardados en 0

Si el modelo no tenía precio en modelos_ia, el costo se guardaba en 0 y el panel del
superadmin no mostraba el gasto. Se recalcula con el precio de la tabla o, si no hay,
con el de respaldo (transcripción 0.006 USD/min, 0.003 si es "mini"; texto 0.15 y
0.60 USD por millón de tokens de entrada y salida).

Revision ID: 0026
Revises: 0025
"""
from alembic import op

revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    update consumo_ia c set costo_usd = round((
        case when c.modelo_transcripcion is not null and coalesce(c.segundos_audio, 0) > 0 then
          c.segundos_audio / 60.0 * coalesce(
            (select m.usd_por_minuto from modelos_ia m where m.modelo = c.modelo_transcripcion),
            case when lower(c.modelo_transcripcion) like '%mini%' then 0.003 else 0.006 end)
        else 0 end
      + coalesce(c.tokens_entrada, 0) / 1000000.0 * coalesce(
            (select m.usd_entrada_millon from modelos_ia m where m.modelo = c.modelo_texto), 0.15)
      + coalesce(c.tokens_salida, 0) / 1000000.0 * coalesce(
            (select m.usd_salida_millon from modelos_ia m where m.modelo = c.modelo_texto), 0.60)
    )::numeric, 6)
    where coalesce(c.costo_usd, 0) = 0
      and (coalesce(c.segundos_audio, 0) > 0 or coalesce(c.tokens_entrada, 0) > 0 or coalesce(c.tokens_salida, 0) > 0)
    """)


def downgrade():
    pass
