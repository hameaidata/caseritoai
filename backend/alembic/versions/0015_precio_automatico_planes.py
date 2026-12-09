"""[v2.1] precio automático de los planes (trigger en Postgres)

[APRENDE] Si un plan tiene precio_automatico = true, su precio se calcula en la
base de datos cada vez que cambian sus dispositivos o minutos de voz, o los
parámetros de costo (parametros_precio), o el modelo de IA en uso o su precio.
Así el precio SIEMPRE cubre los costos y deja el margen objetivo.

  costo IA por minuto (S/) = (US$/min transcripción
                              + (tokens_entrada·US$ entrada + tokens_salida·US$ salida)/1e6 · 60/segundos_por_comando)
                             · tipo_cambio / (1 − retención no domiciliados)
  necesario = minutos·uso_minutos·costo_minuto + costo_fijo_mensual/clientes_estimados
              + dispositivos·cargo_por_dispositivo + comisión fija Culqi
  precio    = necesario / (1/(1+IGV) − comisión % Culqi − margen_objetivo/(1 − renta))
  redondeado hacia arriba a un precio que termina en .90

Los cuatro planes sembrados en 0014 pasan a precio automático; cualquier otro
plan queda con precio manual (precio_automatico = false).

Revision ID: 0015
Revises: 0014
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


_SENTENCIAS = [
    r"""
create or replace function calcular_precio_plan_cents(p_dispositivos int, p_minutos int) returns int
    language plpgsql stable as $$
    declare
      pr parametros_precio%rowtype;
      m_trans text; m_texto text;
      t numeric; pin numeric; pout numeric;
      costo_min numeric; necesario numeric; den numeric; precio numeric;
    begin
      select * into pr from parametros_precio where id = 1;
      if not found then
        raise exception 'Faltan los parámetros de precio (tabla parametros_precio)';
      end if;
      select modelo_transcripcion, modelo_interpretacion into m_trans, m_texto from configuracion_sistema where id = 1;
      select usd_por_minuto into t from modelos_ia where modelo = coalesce(m_trans, 'whisper-1');
      select usd_entrada_millon, usd_salida_millon into pin, pout from modelos_ia where modelo = coalesce(m_texto, 'gpt-4o-mini');
      -- céntimos de sol por minuto de voz, con la retención a no domiciliados asumida
      costo_min := (coalesce(t, 0) + (pr.tokens_entrada * coalesce(pin, 0) + pr.tokens_salida * coalesce(pout, 0))
                    / 1000000.0 * 60 / pr.segundos_por_comando)
                   * pr.tipo_cambio / (1 - pr.retencion_no_domiciliados) * 100;
      necesario := p_minutos * pr.uso_minutos * costo_min
                   + pr.costo_fijo_mensual_cents::numeric / pr.clientes_estimados
                   + p_dispositivos * pr.cargo_por_dispositivo_cents
                   + pr.culqi_fijo_cents;
      den := 1 / (1 + pr.igv) - pr.culqi_pct - pr.margen_objetivo / (1 - pr.renta);
      if den <= 0.05 then
        raise exception 'El margen objetivo es demasiado alto para estos costos (parametros_precio)';
      end if;
      precio := necesario / den;
      return (ceil((precio + 10) / 100) * 100 - 10)::int;   -- termina en .90
    end $$
""",
    r"""
create or replace function trg_planes_precio_automatico() returns trigger
    language plpgsql as $$
    begin
      if new.precio_automatico then
        new.precio_cents := calcular_precio_plan_cents(new.dispositivos, new.minutos_voz_mes);
      end if;
      return new;
    end $$
""",
    r"""
drop trigger if exists planes_precio_automatico on planes
""",
    r"""
create trigger planes_precio_automatico
      before insert or update of dispositivos, minutos_voz_mes, precio_automatico, precio_cents on planes
      for each row execute function trg_planes_precio_automatico()
""",
    r"""
-- Cambió un costo: se recalculan los planes automáticos
    create or replace function trg_recalcular_planes_automaticos() returns trigger
    language plpgsql as $$
    begin
      update planes set precio_automatico = true where precio_automatico;
      return null;
    end $$
""",
    r"""
drop trigger if exists parametros_precio_recalcula on parametros_precio
""",
    r"""
create trigger parametros_precio_recalcula after update on parametros_precio
      for each statement execute function trg_recalcular_planes_automaticos()
""",
    r"""
drop trigger if exists modelos_ia_recalcula on modelos_ia
""",
    r"""
create trigger modelos_ia_recalcula after insert or update on modelos_ia
      for each statement execute function trg_recalcular_planes_automaticos()
""",
    r"""
drop trigger if exists config_modelos_recalcula on configuracion_sistema
""",
    r"""
create trigger config_modelos_recalcula after update of modelo_transcripcion, modelo_interpretacion on configuracion_sistema
      for each statement execute function trg_recalcular_planes_automaticos()
""",
]


def upgrade() -> None:
    insp = inspect(op.get_bind())
    if "parametros_precio" not in insp.get_table_names():
        op.create_table(
            "parametros_precio",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("tipo_cambio", sa.Numeric(8, 4), nullable=False, server_default="3.48"),
            sa.Column("segundos_por_comando", sa.Numeric(6, 2), nullable=False, server_default="8"),
            sa.Column("tokens_entrada", sa.Integer, nullable=False, server_default="950"),
            sa.Column("tokens_salida", sa.Integer, nullable=False, server_default="80"),
            sa.Column("retencion_no_domiciliados", sa.Numeric(5, 4), nullable=False, server_default="0.30"),
            sa.Column("igv", sa.Numeric(5, 4), nullable=False, server_default="0.18"),
            sa.Column("culqi_pct", sa.Numeric(6, 4), nullable=False, server_default="0.0399"),
            sa.Column("culqi_fijo_cents", sa.Integer, nullable=False, server_default="30"),
            sa.Column("renta", sa.Numeric(5, 4), nullable=False, server_default="0.10"),
            sa.Column("costo_fijo_mensual_cents", sa.Integer, nullable=False, server_default="26960"),
            sa.Column("clientes_estimados", sa.Integer, nullable=False, server_default="20"),
            sa.Column("uso_minutos", sa.Numeric(4, 3), nullable=False, server_default="0.5"),
            sa.Column("margen_objetivo", sa.Numeric(4, 3), nullable=False, server_default="0.20"),
            sa.Column("cargo_por_dispositivo_cents", sa.Integer, nullable=False, server_default="400"),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.CheckConstraint("id = 1", name="ck_parametros_precio_una_fila"),
            sa.CheckConstraint("segundos_por_comando > 0 and clientes_estimados > 0", name="ck_parametros_precio_positivos"),
            sa.CheckConstraint("retencion_no_domiciliados >= 0 and retencion_no_domiciliados < 1 and renta >= 0 and renta < 1 "
                               "and uso_minutos >= 0 and uso_minutos <= 1 and margen_objetivo >= 0", name="ck_parametros_precio_rangos"),
        )
    # Siembra explícita (la tabla también puede haberla creado una migración de sincronización
    # a partir del modelo, sin valores por defecto en la base de datos).
    op.execute("""
    insert into parametros_precio (id, tipo_cambio, segundos_por_comando, tokens_entrada, tokens_salida,
        retencion_no_domiciliados, igv, culqi_pct, culqi_fijo_cents, renta, costo_fijo_mensual_cents,
        clientes_estimados, uso_minutos, margen_objetivo, cargo_por_dispositivo_cents)
    values (1, 3.48, 8, 950, 80, 0.30, 0.18, 0.0399, 30, 0.10, 26960, 20, 0.5, 0.20, 400)
    on conflict (id) do nothing
    """)
    if "precio_automatico" not in {c["name"] for c in insp.get_columns("planes")}:
        op.add_column("planes", sa.Column("precio_automatico", sa.Boolean, nullable=False, server_default=sa.text("false")))

    for sql in _SENTENCIAS:
        op.execute(sql)

    # Planes iniciales con precio automático (el trigger calcula precio_cents):
    # Bodega 1 disp./600 min, Local 3 disp./1500 min, Local 5 disp./2400 min,
    # Empresa 10 disp./4500 min → S/49.90, S/91.90, S/133.90, S/233.90 con los
    # parámetros sembrados arriba. Solo toca los cuatro planes sembrados en 0014.
    op.execute("""
    update planes set
      dispositivos = case codigo when 'bodega-1' then 1 when 'local-3' then 3
                                 when 'local-5' then 5 when 'empresa-10' then 10 end,
      minutos_voz_mes = case codigo when 'bodega-1' then 600 when 'local-3' then 1500
                                    when 'local-5' then 2400 when 'empresa-10' then 4500 end,
      precio_automatico = true
    where codigo in ('bodega-1', 'local-3', 'local-5', 'empresa-10')
    """)

    # Prueba gratuita: 3 días, 1 celular (plan Bodega) y voz ilimitada (planes_service).
    # Solo aplica a los negocios que se registren desde ahora: cada suscripción
    # guarda sus días de prueba al registrarse.
    op.execute("""
    update configuracion_sistema
       set trial_days = 3,
           trial_plan_id = coalesce((select id from planes where codigo = 'bodega-1'), trial_plan_id)
     where id = 1
    """)


def downgrade() -> None:
    for sql in ("drop trigger if exists config_modelos_recalcula on configuracion_sistema",
                "drop trigger if exists modelos_ia_recalcula on modelos_ia",
                "drop trigger if exists parametros_precio_recalcula on parametros_precio",
                "drop trigger if exists planes_precio_automatico on planes",
                "drop function if exists trg_recalcular_planes_automaticos()",
                "drop function if exists trg_planes_precio_automatico()",
                "drop function if exists calcular_precio_plan_cents(int, int)"):
        op.execute(sql)
    op.drop_column("planes", "precio_automatico")
    op.drop_table("parametros_precio")
