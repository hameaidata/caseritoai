"""[v2.1] planes en tabla, cuenta Culqi por plan, precios de modelos IA y consumo de IA

Siembra con los datos actuales (precios de configuracion_sistema), así que el
día del despliegue los clientes ven exactamente los mismos planes y precios.
La clave secreta de Culqi solo se copia si TIENE formato de Culqi (sk_test_ /
sk_live_): otra cosa (p. ej. una clave de OpenAI pegada por error) se descarta.

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql as pg

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None

UUID = pg.UUID(as_uuid=True)


def _cols(tabla):
    return {c["name"] for c in inspect(op.get_bind()).get_columns(tabla)}


def upgrade() -> None:
    tablas = set(inspect(op.get_bind()).get_table_names())

    if "cuentas_culqi" not in tablas:
        op.create_table(
            "cuentas_culqi",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("nombre", sa.String(100), nullable=False),
            sa.Column("modo", sa.String(10), nullable=False, server_default="test"),
            sa.Column("public_key", sa.String(200), nullable=False, server_default=""),
            sa.Column("secret_key", sa.String(300), nullable=True),
            sa.Column("activa", sa.Boolean, nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
    if "planes" not in tablas:
        op.create_table(
            "planes",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("codigo", sa.String(40), nullable=False, unique=True),
            sa.Column("nombre", sa.String(100), nullable=False),
            sa.Column("descripcion", sa.Text, nullable=True),
            sa.Column("dispositivos", sa.Integer, nullable=False),
            sa.Column("precio_cents", sa.Integer, nullable=False),
            sa.Column("duracion_dias", sa.Integer, nullable=False, server_default=sa.text("30")),
            sa.Column("minutos_voz_mes", sa.Integer, nullable=False, server_default=sa.text("0")),
            sa.Column("cuenta_culqi_id", UUID, sa.ForeignKey("cuentas_culqi.id"), nullable=False),
            sa.Column("activo", sa.Boolean, nullable=False, server_default=sa.text("true")),
            sa.Column("destacado", sa.Boolean, nullable=False, server_default=sa.text("false")),
            sa.Column("orden", sa.Integer, nullable=False, server_default=sa.text("0")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.CheckConstraint("dispositivos >= 1", name="ck_planes_dispositivos"),
            sa.CheckConstraint("precio_cents > 0", name="ck_planes_precio"),
            sa.CheckConstraint("duracion_dias >= 1", name="ck_planes_duracion"),
            sa.CheckConstraint("minutos_voz_mes >= 0", name="ck_planes_minutos"),
        )
    if "modelos_ia" not in tablas:
        op.create_table(
            "modelos_ia",
            sa.Column("modelo", sa.String(60), primary_key=True),
            sa.Column("tipo", sa.String(20), nullable=False),
            sa.Column("usd_por_minuto", sa.Numeric(10, 6), nullable=True),
            sa.Column("usd_entrada_millon", sa.Numeric(10, 4), nullable=True),
            sa.Column("usd_salida_millon", sa.Numeric(10, 4), nullable=True),
            sa.Column("se_apaga_el", sa.Date, nullable=True),
            sa.Column("nota", sa.String(200), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
    if "consumo_ia" not in tablas:
        op.create_table(
            "consumo_ia",
            sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
            sa.Column("negocio_id", UUID, nullable=False),
            sa.Column("usuario_id", UUID, nullable=True),
            sa.Column("plan_id", UUID, nullable=True),
            sa.Column("funcion", sa.String(30), nullable=False),
            sa.Column("modelo_transcripcion", sa.String(60), nullable=True),
            sa.Column("segundos_audio", sa.Numeric(9, 2), nullable=False, server_default=sa.text("0")),
            sa.Column("modelo_texto", sa.String(60), nullable=True),
            sa.Column("tokens_entrada", sa.Integer, nullable=False, server_default=sa.text("0")),
            sa.Column("tokens_salida", sa.Integer, nullable=False, server_default=sa.text("0")),
            sa.Column("costo_usd", sa.Numeric(12, 6), nullable=False, server_default=sa.text("0")),
            sa.Column("clave_propia", sa.Boolean, nullable=False, server_default=sa.text("false")),
            sa.Column("exito", sa.Boolean, nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index("ix_consumo_ia_negocio_fecha", "consumo_ia", ["negocio_id", "created_at"])

    cs = _cols("configuracion_sistema")
    if "modelo_transcripcion" not in cs:
        op.add_column("configuracion_sistema", sa.Column("modelo_transcripcion", sa.String(60), nullable=False, server_default="whisper-1"))
    if "modelo_interpretacion" not in cs:
        op.add_column("configuracion_sistema", sa.Column("modelo_interpretacion", sa.String(60), nullable=False, server_default="gpt-4o-mini"))
    if "trial_plan_id" not in cs:
        op.add_column("configuracion_sistema", sa.Column("trial_plan_id", UUID, sa.ForeignKey("planes.id"), nullable=True))
    su = _cols("suscripciones")
    if "plan_id" not in su:
        op.add_column("suscripciones", sa.Column("plan_id", UUID, sa.ForeignKey("planes.id"), nullable=True))
    if "minutos_voz_mes" not in su:
        op.add_column("suscripciones", sa.Column("minutos_voz_mes", sa.Integer, nullable=True))
    pa = _cols("pagos_suscripcion")
    if "plan_id" not in pa:
        op.add_column("pagos_suscripcion", sa.Column("plan_id", UUID, sa.ForeignKey("planes.id"), nullable=True))
    if "cuenta_culqi_id" not in pa:
        op.add_column("pagos_suscripcion", sa.Column("cuenta_culqi_id", UUID, sa.ForeignKey("cuentas_culqi.id"), nullable=True))

    # ── Siembra con los datos actuales ───────────────────────────────────────
    op.execute("""
    insert into cuentas_culqi (id, nombre, modo, public_key, secret_key, activa)
    select gen_random_uuid(), 'Culqi principal',
           case when coalesce(c.culqi_public_key, '') like 'pk_live%' then 'live' else 'test' end,
           coalesce(c.culqi_public_key, ''),
           case when c.culqi_secret_key like 'sk\\_test\\_%' or c.culqi_secret_key like 'sk\\_live\\_%'
                then c.culqi_secret_key end,
           true
    from (select 1) x left join configuracion_sistema c on c.id = 1
    where not exists (select 1 from cuentas_culqi)
    """)
    op.execute("""
    insert into planes (id, codigo, nombre, descripcion, dispositivos, precio_cents, duracion_dias,
                        minutos_voz_mes, cuenta_culqi_id, activo, destacado, orden)
    select gen_random_uuid(), p.codigo, p.nombre, p.descripcion, p.disp, p.precio, 30, p.minutos,
           (select id from cuentas_culqi order by created_at limit 1), true, p.destacado, p.orden
    from (select 1) x left join configuracion_sistema c on c.id = 1
    cross join lateral (values
      ('bodega-1',   'Bodega Familiar',          'Para la bodega atendida por la familia', 1,
        coalesce(c.plan_1_dispositivo_cents, 3990),   600, false, 1),
      ('local-3',    'Local (3 dispositivos)',   'Para locales con un pequeño equipo',      3,
        coalesce(c.plan_3_dispositivos_cents, 9990),  1500, true,  2),
      ('local-5',    'Local (5 dispositivos)',   'Para locales con más personal',           5,
        coalesce(c.plan_5_dispositivos_cents, 15990), 2400, false, 3),
      ('empresa-10', 'Empresa',                  'Para empresas con varios puntos de venta', 10,
        coalesce(c.plan_10_dispositivos_cents, 28990), 4500, false, 4)
    ) as p(codigo, nombre, descripcion, disp, precio, minutos, destacado, orden)
    where not exists (select 1 from planes)
    """)
    op.execute("""
    insert into modelos_ia (modelo, tipo, usd_por_minuto, usd_entrada_millon, usd_salida_millon, se_apaga_el, nota)
    values
      ('whisper-1',              'transcripcion', 0.006,  null, null, '2027-02-26', 'OpenAI lo apaga el 26-feb-2027'),
      ('gpt-transcribe',         'transcripcion', 0.0045, null, null, null,         'Reemplazo recomendado de whisper-1'),
      ('gpt-4o-mini-transcribe', 'transcripcion', 0.003,  null, null, '2027-02-26', 'OpenAI lo apaga el 26-feb-2027'),
      ('gpt-4o',                 'texto',         null,   2.50, 10.00, '2027-01-14', 'Caro; OpenAI lo apaga el 14-ene-2027'),
      ('gpt-4o-mini',            'texto',         null,   0.15, 0.60,  '2027-01-14', 'OpenAI lo apaga el 14-ene-2027'),
      ('gpt-6-luna',             'texto',         null,   0.10, 0.50,  null,         'Reemplazo indicado por OpenAI; verificar precio y probar antes de usar')
    on conflict (modelo) do nothing
    """)
    op.execute("""
    update configuracion_sistema set trial_plan_id = (select id from planes where dispositivos = coalesce(max_dispositivos_por_negocio, 3)
                                                       order by orden limit 1)
    where id = 1 and trial_plan_id is null
    """)
    # Suscripciones ya pagadas: enlazar a su plan por el "(N disp.)" del nombre
    op.execute("""
    update suscripciones s set plan_id = p.id, minutos_voz_mes = p.minutos_voz_mes
    from planes p
    where s.plan_id is null and s.plan_nombre ~ '\\(\\d+ disp'
      and p.id = (select id from planes where dispositivos = substring(s.plan_nombre from '\\((\\d+) disp')::int
                  order by orden limit 1)
    """)


def downgrade() -> None:
    op.drop_column("pagos_suscripcion", "cuenta_culqi_id")
    op.drop_column("pagos_suscripcion", "plan_id")
    op.drop_column("suscripciones", "minutos_voz_mes")
    op.drop_column("suscripciones", "plan_id")
    op.drop_column("configuracion_sistema", "trial_plan_id")
    op.drop_column("configuracion_sistema", "modelo_interpretacion")
    op.drop_column("configuracion_sistema", "modelo_transcripcion")
    op.drop_index("ix_consumo_ia_negocio_fecha", table_name="consumo_ia")
    op.drop_table("consumo_ia")
    op.drop_table("modelos_ia")
    op.drop_table("planes")
    op.drop_table("cuentas_culqi")
