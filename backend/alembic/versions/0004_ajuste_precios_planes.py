"""ajuste de precios de planes según segmento de mercado real

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-01

Cambios:
  1. Actualiza los precios de los 4 planes en configuracion_sistema (fila
     singleton, id=1) a valores calibrados con el mercado objetivo real
     (bodegas/tiendas familiares, locales de 3-5 personas, empresas 10+)
     y el costo real de OpenAI a volúmenes de venta reales.
     Ver ANALISIS_ESTADO_Y_PRECIOS.md para el detalle del cálculo.

     Antes → Ahora:
       1 dispositivo  (Bodega Familiar): S/19.00 → S/39.90
       3 dispositivos (Local):           S/39.00 → S/99.90
       5 dispositivos (Local):           S/59.00 → S/159.90
       10 dispositivos (Empresa):        S/99.00 → S/289.90

  Solo actualiza si el valor actual sigue siendo el default anterior — si
  el dueño ya cambió manualmente algún precio, no lo pisa.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers
revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

PRECIOS_ANTERIORES = {
    'plan_1_dispositivo_cents': 1900,
    'plan_3_dispositivos_cents': 3900,
    'plan_5_dispositivos_cents': 5900,
    'plan_10_dispositivos_cents': 9900,
}
PRECIOS_NUEVOS = {
    'plan_1_dispositivo_cents': 3990,
    'plan_3_dispositivos_cents': 9990,
    'plan_5_dispositivos_cents': 15990,
    'plan_10_dispositivos_cents': 28990,
}


def upgrade() -> None:
    bind = op.get_bind()
    for columna, valor_anterior in PRECIOS_ANTERIORES.items():
        valor_nuevo = PRECIOS_NUEVOS[columna]
        bind.execute(
            sa.text(
                f"UPDATE configuracion_sistema "
                f"SET {columna} = :nuevo "
                f"WHERE id = 1 AND {columna} = :anterior"
            ),
            {"nuevo": valor_nuevo, "anterior": valor_anterior},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for columna, valor_anterior in PRECIOS_ANTERIORES.items():
        valor_nuevo = PRECIOS_NUEVOS[columna]
        bind.execute(
            sa.text(
                f"UPDATE configuracion_sistema "
                f"SET {columna} = :anterior "
                f"WHERE id = 1 AND {columna} = :nuevo"
            ),
            {"anterior": valor_anterior, "nuevo": valor_nuevo},
        )
