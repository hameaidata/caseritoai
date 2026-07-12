"""base schema — crea todas las tablas del modelo si no existen

Revision ID: 0000
Revises:
Create Date: 2026-07-04

Por qué existe esta migración: toda la cadena de migraciones (0001 en
adelante) fue escrita asumiendo que las tablas base (negocios, usuarios,
clientes, productos, ventas, suscripciones, etc.) YA EXISTÍAN — porque en
desarrollo siempre corrían primero contra una base donde `Base.metadata.
create_all()` ya las había creado (ver app/main.py, solo se ejecuta si
DEBUG=true). Esa cadena nunca se probó contra una base de producción 100%
vacía (como una recién creada en Neon) hasta ahora — y falla con
`NoSuchTableError` en la primera migración (0001), porque intenta inspeccionar
columnas de una tabla que en una base nueva nunca se creó.

Esta migración resuelve eso siendo la nueva raíz de la cadena: usa
`Base.metadata.create_all(checkfirst=True)`, el mismo mecanismo que ya usa
app/main.py en modo DEBUG, pero ahora dentro de una migración real de Alembic
para que también corra en producción. `checkfirst=True` es clave — es
idempotente por diseño: en una base 100% nueva (Neon) crea todo desde cero;
en una base de desarrollo donde las tablas ya existían de antes, no hace nada
y deja que 0001 siga con sus ALTER/CREATE puntuales tal como estaban escritos.
"""
from alembic import op

# revision identifiers
revision = '0000'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Import diferido: evita ciclos de import al cargar env.py y asegura que
    # TODOS los modelos (app.models) ya se registraron en Base.metadata antes
    # de llamar a create_all.
    import app.models  # noqa: F401
    from app.db.base import Base

    bind = op.get_bind()
    Base.metadata.create_all(bind, checkfirst=True)


def downgrade() -> None:
    # Downgrade intencionalmente deshabilitado: esta migración puede crear
    # decenas de tablas de golpe (todo el esquema base) y las migraciones
    # posteriores (0001+) ya le agregaron columnas/tablas propias encima.
    # Un downgrade real requeriría deshacer TODA la cadena en orden inverso
    # primero — no tiene sentido intentar un drop_all aislado acá. Si de
    # verdad necesitas destruir el esquema completo, hazlo explícitamente
    # con Base.metadata.drop_all fuera de Alembic, nunca con "alembic downgrade".
    raise NotImplementedError(
        "Downgrade de la migración base no soportado — ver comentario en el código."
    )
