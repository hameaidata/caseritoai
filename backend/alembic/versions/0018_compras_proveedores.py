"""[v2.2] Compras a proveedores: comprobantes, cuentas por pagar, equivalencias y kárdex

- proveedores: RUC/RUT/NIT hasta 20 caracteres y datos de contacto (nombre
  comercial, dirección, correo, vendedor, días de crédito).
- movimientos_proveedores: tipo de comprobante, serie, número, fecha de emisión,
  moneda y tipo de cambio, contado/crédito, vencimiento, monto pagado, medio de
  pago, número de operación, origen y usuario. Índice único por comprobante.
- detalles_compra: líneas "por asociar" (producto_id NULL), código del proveedor
  y presentación.
- aplicaciones_pago (qué pago cubrió qué compra) y productos_proveedor
  (equivalencias de código y último costo).
- kardex: proveedor_id y compra_id.
- configuracion_negocio: servicio adicional de lectura de documentos.

Datos existentes: las compras quedan como CRÉDITO con fecha de emisión = fecha
de registro y moneda del país; los pagos ya hechos se aplican a las compras más
antiguas (FIFO); el kárdex y las equivalencias se llenan con lo que ya había.
Idempotente (la migración 0000 crea las tablas desde los modelos).

Revision ID: 0018
Revises: 0017
"""
import uuid
from decimal import Decimal

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql as pg

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None

UUID = pg.UUID(as_uuid=True)


def _cols(tabla):
    return {c["name"] for c in inspect(op.get_bind()).get_columns(tabla)}


def _agregar(tabla, *columnas):
    existentes = _cols(tabla)
    for c in columnas:
        if c.name not in existentes:
            op.add_column(tabla, c)


def upgrade() -> None:
    conn = op.get_bind()
    insp = inspect(conn)

    op.alter_column("proveedores", "ruc", type_=sa.String(20), existing_nullable=True)
    _agregar("proveedores",
             sa.Column("nombre_comercial", sa.String(200), nullable=True),
             sa.Column("direccion", sa.String(300), nullable=True),
             sa.Column("email", sa.String(150), nullable=True),
             sa.Column("vendedor", sa.String(100), nullable=True),
             sa.Column("dias_credito", sa.Integer(), nullable=False, server_default="0"))

    _agregar("movimientos_proveedores",
             sa.Column("tipo_comprobante", sa.String(20), nullable=True),
             sa.Column("serie", sa.String(10), nullable=True),
             sa.Column("numero", sa.String(20), nullable=True),
             sa.Column("fecha_emision", sa.Date(), nullable=True),
             sa.Column("moneda", sa.String(3), nullable=True),
             sa.Column("tipo_cambio", sa.Numeric(12, 4), nullable=True),
             sa.Column("monto_moneda", sa.Numeric(14, 2), nullable=True),
             sa.Column("condicion", sa.String(10), nullable=True),
             sa.Column("fecha_vencimiento", sa.Date(), nullable=True),
             sa.Column("monto_pagado", sa.Numeric(12, 2), nullable=False, server_default="0"),
             sa.Column("medio_pago", sa.String(20), nullable=True),
             sa.Column("numero_operacion", sa.String(50), nullable=True),
             sa.Column("origen", sa.String(10), nullable=True),
             sa.Column("usuario_id", UUID, sa.ForeignKey("usuarios.id"), nullable=True))

    op.alter_column("detalles_compra", "producto_id", nullable=True)
    _agregar("detalles_compra",
             sa.Column("codigo_proveedor", sa.String(50), nullable=True),
             sa.Column("presentacion", sa.String(50), nullable=True))

    _agregar("kardex",
             sa.Column("proveedor_id", UUID, sa.ForeignKey("proveedores.id"), nullable=True),
             sa.Column("compra_id", UUID, sa.ForeignKey("movimientos_proveedores.id"), nullable=True))
    op.execute("create index if not exists ix_kardex_proveedor_id on kardex (proveedor_id)")
    op.execute("create index if not exists ix_kardex_compra_id on kardex (compra_id)")

    _agregar("configuracion_negocio",
             sa.Column("lectura_documentos_activa", sa.Boolean(), nullable=False, server_default=sa.false()),
             sa.Column("lectura_documentos_cupo", sa.Integer(), nullable=False, server_default="0"),
             sa.Column("lectura_documentos_solicitada_at", sa.DateTime(timezone=True), nullable=True))

    if not insp.has_table("aplicaciones_pago"):
        op.create_table(
            "aplicaciones_pago",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("negocio_id", UUID, sa.ForeignKey("negocios.id"), nullable=False),
            sa.Column("pago_id", UUID, sa.ForeignKey("movimientos_proveedores.id"), nullable=False),
            sa.Column("compra_id", UUID, sa.ForeignKey("movimientos_proveedores.id"), nullable=False),
            sa.Column("monto", sa.Numeric(12, 2), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    for col in ("negocio_id", "pago_id", "compra_id"):
        op.execute(f"create index if not exists ix_aplicaciones_pago_{col} on aplicaciones_pago ({col})")

    if not insp.has_table("productos_proveedor"):
        op.create_table(
            "productos_proveedor",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("negocio_id", UUID, sa.ForeignKey("negocios.id"), nullable=False),
            sa.Column("proveedor_id", UUID, sa.ForeignKey("proveedores.id"), nullable=False),
            sa.Column("producto_id", UUID, sa.ForeignKey("productos.id"), nullable=False),
            sa.Column("codigo_proveedor", sa.String(50), nullable=True),
            sa.Column("descripcion_proveedor", sa.String(300), nullable=True),
            sa.Column("ultimo_costo", sa.Numeric(12, 4), nullable=True),
            sa.Column("ultima_compra", sa.Date(), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    for col in ("negocio_id", "proveedor_id", "producto_id"):
        op.execute(f"create index if not exists ix_productos_proveedor_{col} on productos_proveedor ({col})")
    op.execute("create unique index if not exists ux_productos_proveedor on productos_proveedor (proveedor_id, producto_id)")

    # ── Datos existentes ─────────────────────────────────────────────────────
    op.execute("""
        update movimientos_proveedores m set
            fecha_emision = coalesce(m.fecha_emision, (m.created_at at time zone 'America/Lima')::date),
            moneda = coalesce(m.moneda, case n.pais when 'CL' then 'CLP' when 'BO' then 'BOB'
                                                     when 'CO' then 'COP' else 'PEN' end),
            condicion = coalesce(m.condicion, case when m.tipo = 'COMPRA' then 'CREDITO' end),
            medio_pago = coalesce(m.medio_pago, case when m.tipo = 'PAGO' then 'EFECTIVO' end),
            origen = coalesce(m.origen, 'MANUAL')
        from negocios n where n.id = m.negocio_id""")
    # "F001-123" / "B001-45" → tipo, serie y número (solo el primero de cada repetido)
    op.execute("""
        with partes as (
            select id, proveedor_id,
                   upper(substring(trim(numero_comprobante) from '^([A-Za-z0-9]{1,4})-')) as serie,
                   ltrim(substring(trim(numero_comprobante) from '-0*([0-9]{1,10})$'), '0') as numero
            from movimientos_proveedores
            where tipo = 'COMPRA' and serie is null and eliminado = false
              and trim(numero_comprobante) ~ '^[A-Za-z0-9]{1,4}-[0-9]{1,10}$'),
        tipadas as (
            select *, case left(serie, 1) when 'F' then 'FACTURA' when 'B' then 'BOLETA' else 'OTRO' end as tipo,
                   row_number() over (partition by proveedor_id, serie, numero order by id) as n
            from partes)
        update movimientos_proveedores m set tipo_comprobante = t.tipo, serie = t.serie,
               numero = coalesce(nullif(t.numero, ''), '0')
        from tipadas t where t.id = m.id and t.n = 1""")
    op.execute("""
        update movimientos_proveedores set tipo_comprobante = case when tiene_igv then 'FACTURA' else 'OTRO' end
        where tipo = 'COMPRA' and tipo_comprobante is null""")
    op.execute("""
        update kardex k set compra_id = m.id, proveedor_id = m.proveedor_id
        from movimientos_proveedores m
        where k.referencia_tipo = 'COMPRA' and k.referencia_id = m.id and k.compra_id is null""")
    op.execute("""
        insert into productos_proveedor (id, negocio_id, proveedor_id, producto_id, descripcion_proveedor,
                                         ultimo_costo, ultima_compra)
        select distinct on (m.proveedor_id, d.producto_id)
               gen_random_uuid(), d.negocio_id, m.proveedor_id, d.producto_id, d.descripcion,
               d.costo_unitario_stock, m.fecha_emision
        from detalles_compra d join movimientos_proveedores m on m.id = d.movimiento_id
        where m.eliminado = false and d.producto_id is not null
        order by m.proveedor_id, d.producto_id, m.created_at desc
        on conflict (proveedor_id, producto_id) do nothing""")

    # Pagos ya hechos → compras más antiguas (FIFO), solo si aún no hay aplicaciones
    if not conn.execute(sa.text("select 1 from aplicaciones_pago limit 1")).first():
        movs = conn.execute(sa.text("""
            select id, negocio_id, proveedor_id, tipo, monto from movimientos_proveedores
            where eliminado = false order by proveedor_id, created_at, id""")).fetchall()
        por_prov = {}
        for m in movs:
            por_prov.setdefault(m.proveedor_id, []).append(m)
        for lista in por_prov.values():
            pendientes = [[m.id, Decimal(m.monto), Decimal(0)] for m in lista if m.tipo == "COMPRA"]
            for pago in (m for m in lista if m.tipo == "PAGO"):
                resto = Decimal(pago.monto)
                for c in pendientes:
                    if resto <= 0:
                        break
                    libre = c[1] - c[2]
                    if libre <= 0:
                        continue
                    aplica = min(libre, resto)
                    c[2] += aplica
                    resto -= aplica
                    conn.execute(sa.text(
                        "insert into aplicaciones_pago (id, negocio_id, pago_id, compra_id, monto) "
                        "values (:i, :n, :p, :c, :m)"),
                        {"i": uuid.uuid4(), "n": pago.negocio_id, "p": pago.id, "c": c[0], "m": aplica})
            for c in pendientes:
                if c[2]:
                    conn.execute(sa.text("update movimientos_proveedores set monto_pagado = :m where id = :i"),
                                 {"m": c[2], "i": c[0]})

    op.execute("""
        create unique index if not exists ux_compras_comprobante
        on movimientos_proveedores (proveedor_id, tipo_comprobante, serie, numero)
        where eliminado = false and serie is not null and numero is not null""")


def downgrade() -> None:
    op.execute("drop index if exists ux_compras_comprobante")
    op.drop_table("productos_proveedor")
    op.drop_table("aplicaciones_pago")
