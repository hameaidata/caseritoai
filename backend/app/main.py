import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import select, text

from app.core.config import settings
from app.db.base import engine, Base, AsyncSessionLocal
from app.api.v1.router import api_router
from app import web_publica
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
    # [v2.3] Tras una migración que cambia el TIPO de una columna, el pooler de Neon puede
    # devolver una sentencia preparada vieja ("cached statement plan is invalid"). SQLAlchemy
    # invalida su caché con ese error: se reintenta con una sesión nueva.
    from sqlalchemy.exc import NotSupportedError
    for intento in range(3):
        try:
            await _seed_configuracion_una_vez()
            return
        except NotSupportedError as e:
            if "InvalidCachedStatement" not in str(e) or intento == 2:
                raise
            logger.warning("Sentencia preparada inválida tras la migración; reintentando el seed (%s)", intento + 1)
            await asyncio.sleep(2)


async def _seed_configuracion_una_vez():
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

# [v2.3] En AWS Lambda el CORS lo pone la Function URL (infra/aws/caseritoai-function-url-cors.json).
# Si FastAPI también lo pusiera, el navegador recibe DOS valores
# ("Access-Control-Allow-Origin: *, https://caserito.hameraidata.com") y bloquea
# la petición: así fallaba la página /pagar de la landing. La app móvil no usa
# CORS, por eso nunca se notó. Fuera de Lambda (local, docker) lo pone FastAPI.
import os as _os  # noqa: E402
if not _os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        # [v2] Antes True. La app autentica con JWT en el header Authorization,
        # no con cookies, así que no necesita credenciales CORS — y "*" + True
        # es una combinación que los navegadores rechazan / es insegura.
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# [v2] Compresión gzip de respuestas >= 1 KB (listas de clientes/ventas,
# reportes, personalización con logo y QR en base64). Un JSON se reduce
# típicamente a una fracción de su tamaño: menos datos móviles y respuestas
# más rápidas en redes lentas.
# [APRENDE] CloudFront NO comprime cuando la cache policy es CachingDisabled
# (la de la API), así que la compresión tiene que hacerla el origen. Mangum
# detecta el cuerpo binario y lo envía en base64; la Function URL lo decodifica.
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def _cache_control_por_defecto(request, call_next):
    """
    [v2] Toda respuesta SIN Cache-Control explícito sale con `no-store`.
    [APRENDE] Defensa en profundidad: la API devuelve datos privados de cada
    negocio. Si alguien cambiara por error la cache policy de CloudFront, este
    header impide que un proxy o CloudFront guarde la respuesta de una bodega y
    se la sirva a otra. Solo los endpoints públicos e iguales para todos (hoy:
    /api/v1/suscripcion/planes) declaran su propio Cache-Control cacheable.
    """
    response = await call_next(request)
    if "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    return response


# [v2.1] Tiempos por petición en CloudWatch + header Server-Timing (ver app/core/medicion.py).
# Se registra el último para que sea el más externo y mida todo.
from app.core import medicion  # noqa: E402
from app.db.base import engine as _engine  # noqa: E402
medicion.instrumentar_engine(_engine)
app.middleware("http")(medicion.middleware)

# [v2.1] Minutos de voz del plan agotados → 402 con un mensaje para el usuario
# (detail en texto, para que también lo muestre la app anterior) y datos para la nueva.
from fastapi.responses import JSONResponse as _JSONResponse  # noqa: E402
from app.services.planes_service import VozAgotada  # noqa: E402


@app.exception_handler(VozAgotada)
async def _voz_agotada(request, exc: VozAgotada):
    return _JSONResponse(status_code=402, content=exc.respuesta())


app.include_router(api_router)
# [v2] Páginas públicas que exige Google Play (/privacidad, /eliminar-cuenta)
app.include_router(web_publica.router)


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
