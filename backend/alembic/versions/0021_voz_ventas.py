"""[v2.2] Voz de ventas: transcripción con gpt-transcribe y apodos aprendidos

- configuracion_sistema.modelo_transcripcion: whisper-1 (o gpt-4o-mini-transcribe)
  → gpt-transcribe, su reemplazo (OpenAI apaga ambos el 26-feb-2027). Si la clave no
  tiene acceso a gpt-transcribe, el servidor usa whisper-1 solo (respaldo automático).
  El trigger config_modelos_recalcula se desactiva SOLO durante este cambio: así los
  precios de los planes NO cambian hoy (el costo baja; el margen sube). Se recalculan
  recién cuando el superadmin edite planes, parámetros o modelos.
- alias_productos: "gaseosa" → Inca Kola 500ml. Se aprende cuando el vendedor corrige
  un producto que la voz no encontró; la próxima vez se reconoce solo.

Revision ID: 0021
Revises: 0020
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql as pg

revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None

UUID = pg.UUID(as_uuid=True)


def upgrade() -> None:
    conn = op.get_bind()
    insp = inspect(conn)
    hay_modelo = conn.execute(sa.text("select 1 from modelos_ia where modelo = 'gpt-transcribe'")).first()
    if hay_modelo:
        tiene_trigger = conn.execute(sa.text(
            "select 1 from pg_trigger where tgname = 'config_modelos_recalcula' and not tgisinternal")).first()
        if tiene_trigger:
            op.execute("alter table configuracion_sistema disable trigger config_modelos_recalcula")
        op.execute("update configuracion_sistema set modelo_transcripcion = 'gpt-transcribe' "
                   "where modelo_transcripcion in ('whisper-1', 'gpt-4o-mini-transcribe')")
        if tiene_trigger:
            op.execute("alter table configuracion_sistema enable trigger config_modelos_recalcula")
    op.alter_column("configuracion_sistema", "modelo_transcripcion", server_default="gpt-transcribe")

    if not insp.has_table("alias_productos"):
        op.create_table(
            "alias_productos",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("negocio_id", UUID, sa.ForeignKey("negocios.id"), nullable=False),
            sa.Column("alias", sa.String(120), nullable=False),          # normalizado: "gaseosa"
            sa.Column("producto_id", UUID, sa.ForeignKey("productos.id"), nullable=False),
            sa.Column("usos", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.execute("create unique index if not exists ux_alias_productos on alias_productos (negocio_id, alias)")
    op.execute("create index if not exists ix_alias_productos_producto_id on alias_productos (producto_id)")


def downgrade() -> None:
    op.drop_table("alias_productos")
