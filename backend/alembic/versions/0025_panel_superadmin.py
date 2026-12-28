"""[v2.2] Panel del superadmin: quién pidió el plan o la lectura de documentos y
minutos de uso de la app por día

- suscripciones.solicitud_contacto_email / solicitud_contacto_plan_id
- configuracion_negocio.lectura_documentos_solicitante / lectura_documentos_mensaje
- actividad_diaria (usuario_id, fecha) → minutos, peticiones, ultimo_ts

Revision ID: 0025
Revises: 0024
"""
from alembic import op
from sqlalchemy import inspect

revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade():
    insp = inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("suscripciones")}
    if "solicitud_contacto_email" not in cols:
        op.execute("alter table suscripciones add column solicitud_contacto_email varchar(200)")
    if "solicitud_contacto_plan_id" not in cols:
        op.execute("alter table suscripciones add column solicitud_contacto_plan_id uuid")
    cols = {c["name"] for c in insp.get_columns("configuracion_negocio")}
    if "lectura_documentos_solicitante" not in cols:
        op.execute("alter table configuracion_negocio add column lectura_documentos_solicitante varchar(200)")
    if "lectura_documentos_mensaje" not in cols:
        op.execute("alter table configuracion_negocio add column lectura_documentos_mensaje varchar(500)")
    op.execute("""create table if not exists actividad_diaria (
        usuario_id uuid not null, fecha date not null, negocio_id uuid not null,
        minutos integer not null default 0, peticiones integer not null default 0,
        ultimo_ts timestamptz not null default now(), primary key (usuario_id, fecha))""")
    op.execute("create index if not exists ix_actividad_negocio_fecha on actividad_diaria (negocio_id, fecha)")


def downgrade():
    op.execute("drop table if exists actividad_diaria")
    op.execute("alter table configuracion_negocio drop column if exists lectura_documentos_mensaje")
    op.execute("alter table configuracion_negocio drop column if exists lectura_documentos_solicitante")
    op.execute("alter table suscripciones drop column if exists solicitud_contacto_plan_id")
    op.execute("alter table suscripciones drop column if exists solicitud_contacto_email")
