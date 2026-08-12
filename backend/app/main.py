import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text

from app.core.config import settings
from app.db.base import engine, Base, AsyncSessionLocal
from app.api.v1.router import api_router
import app.models  # noqa: F401 — necesario para que create_all registre todas las tablas
from app.models.configuracion import ConfiguracionSistema
from app.services.scheduler_service import iniciar_scheduler_suscripciones

logger = logging.getLogger(__name__)


async def _esperar_db(reintentos: int = 15, espera: float = 2.0) -> None:
    """
    Espera a que PostgreSQL esté listo antes de continuar el startup.
    Necesario en Docker cuando el contenedor de la API arranca casi al mismo
    tiempo que el de la base de datos.
    """
    for intento in range(1, reintentos + 1):
        try:
            async with engine.begin() as conn:
                await conn.execute(text("SELECT 1"))
            return  # conexión exitosa
        except Exception as e:
            if intento == reintentos:
                raise RuntimeError(f"No se pudo conectar a la base de datos después de {reintentos} intentos: {e}") from e
            logger.warning(f"DB no lista (intento {intento}/{reintentos}), reintentando en {espera}s...")
            await asyncio.sleep(espera)


async def _seed_configuracion():
    """
    Crea el registro singleton de ConfiguracionSistema si no existe.
    Los valores reales (Culqi, OpenAI, planes) se gestionan desde el panel admin
    y se persisten en la base de datos; el seed solo garantiza que exista la fila.
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(ConfiguracionSistema).where(ConfiguracionSistema.id == 1))
        if not result.scalar_one_or_none():
            config = ConfiguracionSistema(
                id=1,
                culqi_public_key=settings.CULQI_PUBLIC_KEY,
                culqi_secret_key=settings.CULQI_SECRET_KEY,
                trial_days=settings.TRIAL_DAYS,
                trial_operations_per_day=settings.TRIAL_OPERATIONS_PER_DAY,
                plan_price_cents=settings.PLAN_PRICE_CENTS,
                plan_name=settings.PLAN_NAME,
            )
            db.add(config)
            await db.commit()
            logger.info("ConfiguracionSistema inicializada con valores base.")
        else:
            logger.info("ConfiguracionSistema ya existe — se mantienen los valores de la base de datos.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Esperar a que PostgreSQL esté realmente disponible
    await _esperar_db()

    # 2. En desarrollo: crear tablas automáticamente (en prod se usa Alembic)
    if settings.DEBUG:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    # 3. Seed: garantizar que exista la configuración del sistema en la DB
    await _seed_configuracion()

    # 4. Job de vencimientos (2d/1d antes + corte automático).
    # - ENABLE_INTERNAL_SCHEDULER=true (servidor siempre encendido, ej. EC2):
    #   corre como tarea de fondo en el propio proceso, como antes.
    # - ENABLE_INTERNAL_SCHEDULER=false (default — Cloud Run u otra
    #   plataforma que escala a cero): NO se arranca nada acá, un cron
    #   externo dispara POST /api/v1/cron/revisar-suscripciones en su lugar
    #   (ver .github/workflows/cron-suscripciones.yml). Una tarea de fondo
    #   dentro del proceso no sobreviviría si el contenedor se apaga por
    #   falta de tráfico.
    tarea_scheduler = None
    if settings.ENABLE_INTERNAL_SCHEDULER:
        tarea_scheduler = asyncio.create_task(iniciar_scheduler_suscripciones())
    else:
        logger.info(
            "ENABLE_INTERNAL_SCHEDULER=false — el job de vencimientos se dispara "
            "externamente via POST /api/v1/cron/revisar-suscripciones."
        )

    yield

    if tarea_scheduler is not None:
        tarea_scheduler.cancel()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health")
async def health():
    return {"status": "ok", "version": settings.APP_VERSION}


@app.get("/")
async def raiz():
    # Antes no existía ninguna ruta en "/" — la API respondía 404 en la raíz
    # del dominio aunque el resto de endpoints (incluido /health) funcionaran
    # bien. Esto solo da una respuesta amistosa para quien visite el dominio
    # directo desde el navegador, no reemplaza a /health (que es el que usan
    # los healthchecks automatizados).
    return {
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "ok",
        "docs": "/docs" if settings.DEBUG else None,
    }
