"""[v2.2] Un proveedor no repite la serie-número de un comprobante (sea boleta, factura u otro)

Antes la unicidad incluía el tipo de comprobante: la misma serie-número podía entrar
como boleta y como factura. Ahora, por proveedor:
- serie + número no se repiten (compras no anuladas);
- sin serie, el número solo no se repite.
Si en la base ya hubiera repetidos, el índice no se crea (la app igual lo valida) para
no romper el despliegue.

Revision ID: 0023
Revises: 0022
"""
from alembic import op

revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    do $$
    begin
      if not exists (
        select 1 from movimientos_proveedores
        where tipo = 'COMPRA' and eliminado = false and serie is not null and numero is not null
        group by proveedor_id, serie, numero having count(*) > 1
      ) then
        create unique index if not exists ux_compras_proveedor_serie_numero on movimientos_proveedores
          (proveedor_id, serie, numero)
          where tipo = 'COMPRA' and eliminado = false and serie is not null and numero is not null;
      end if;
    end $$;
    """)
    op.execute("""
    do $$
    begin
      if not exists (
        select 1 from movimientos_proveedores
        where tipo = 'COMPRA' and eliminado = false and serie is null and numero is not null
        group by proveedor_id, numero having count(*) > 1
      ) then
        create unique index if not exists ux_compras_proveedor_numero_sin_serie on movimientos_proveedores
          (proveedor_id, numero)
          where tipo = 'COMPRA' and eliminado = false and serie is null and numero is not null;
      end if;
    end $$;
    """)


def downgrade():
    op.execute("drop index if exists ux_compras_proveedor_numero_sin_serie")
    op.execute("drop index if exists ux_compras_proveedor_serie_numero")
