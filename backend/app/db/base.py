# [APRENDE] Conexión a la base de datos (Neon PostgreSQL) con SQLAlchemy async.
# engine = el "conector" a la BD; AsyncSessionLocal = fábrica de sesiones
# (una por request, vía get_db); Base = clase madre de todos los modelos
# (tablas). Lo importante aquí es la estrategia de conexiones: ver abajo.
import os

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool
from app.core.config import settings

# AWS inyecta esta variable automáticamente en todo runtime Lambda — no hace
# falta configurarla a mano, sirve para detectar el entorno sin flags nuevos.
_EN_LAMBDA = bool(os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))

if _EN_LAMBDA:
    # En Lambda cada contenedor atiende UNA invocación a la vez — un pool de
    # 10+20 conexiones por contenedor (como en EC2/servidor siempre encendido)
    # multiplicado por decenas de contenedores concurrentes puede agotar el
    # límite de conexiones de Neon en segundos. NullPool: cada invocación abre
    # su propia conexión y la cierra al terminar, sin mantener un pool vivo
    # dentro del contenedor. Usa la connection string "pooled" de Neon
    # (con -pooler en el host) como DATABASE_URL para que Neon multiplexe esas
    # conexiones del lado del servidor vía PgBouncer.
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        poolclass=NullPool,
    )
else:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
    )

AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
