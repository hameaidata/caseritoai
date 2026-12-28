# [APRENDE] Configuración central. pydantic-settings lee cada atributo de
# Settings desde (1) variables de entorno — en Lambda vienen de
# infra/aws/caseritoai-lambda-env.json vía infra/scripts/caseritoai_infra.py —
# o (2) backend/.env en tu PC. Valida tipos al arrancar: si SMTP_PORT no es
# un número, la app falla de inmediato con un error claro (fail fast).
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
import secrets


class Settings(BaseSettings):
    # App
    APP_NAME: str = "CaseritoAI"
    # [v2] Versión 2.0.0 — /health la devuelve, y el smoke test del pipeline
    # (.github/workflows/deploy-caseritoai.yml) la usa para confirmar que la
    # Lambda ya está sirviendo el código nuevo.
    APP_VERSION: str = "2.0.0"
    DEBUG: bool = False
    # [v2] Antes: SECRET_KEY = secrets.token_urlsafe(32) por defecto. En Lambda
    # eso generaba una clave DISTINTA en cada cold start (sesiones invalidadas
    # al azar) y otra distinta en caseritoai-ws (WebSocket siempre 401) si la
    # variable faltaba. Ahora: vacía por defecto; en producción (DEBUG=false)
    # la app se niega a arrancar sin ella (ver _validar_produccion abajo). En
    # desarrollo (DEBUG=true) se genera una temporal para no estorbar.
    SECRET_KEY: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://user:password@localhost:5432/caseritoai"

    # [v2] Redis (Upstash, siempre `rediss://` con TLS) — caché de sesiones.
    # Hasta v1 REDIS_URL existía pero ningún módulo lo usaba. Desde v2 lo usa
    # app/services/sesion_cache.py. Vacío = modo solo-Postgres (todo funciona,
    # sin caché y sin revocación hacia el WebSocket).
    REDIS_URL: str = ""
    # Timeout corto: si Upstash se pone lento, se cae a Postgres en vez de
    # demorar cada request.
    REDIS_TIMEOUT_SECONDS: float = 0.5
    # Cada cuánto, como máximo, se re-verifica una sesión contra Postgres.
    SESSION_CACHE_TTL_SECONDS: int = 900
    # Interruptor de emergencia: false = comportamiento v1 (solo firma JWT,
    # sin verificar la tabla sesiones_usuario). Solo para un rollback rápido
    # por variable de entorno, sin redeploy.
    VALIDAR_SESIONES: bool = True

    # Scheduler de vencimientos de suscripción
    # False (recomendado en Cloud Run / cualquier plataforma que escala a
    # cero): el job diario se dispara desde afuera vía POST /api/v1/cron/
    # revisar-suscripciones (ver GitHub Actions en .github/workflows), porque
    # una tarea de fondo en el propio proceso no sobrevive si el contenedor
    # se apaga por falta de tráfico.
    # True (EC2/Droplet siempre encendido): mantiene el comportamiento
    # anterior, un asyncio.create_task corriendo para siempre en el proceso.
    ENABLE_INTERNAL_SCHEDULER: bool = False
    # Secreto compartido para autenticar al cron externo. Genera con:
    #   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
    # Si queda vacío, el endpoint de cron rechaza toda llamada (falla segura).
    CRON_SECRET: str = ""

    # AWS
    AWS_REGION: str = "us-east-1"
    AWS_S3_BUCKET: str = "caseritoai-reports"

    # WebSocket (tiempo real) — ver app/websocket_handler.py y
    # app/services/realtime_service.py. Tabla de conexiones activas en
    # DynamoDB (no Postgres: son datos efímeros de alta escritura, no
    # relacionales, y el Lambda de $connect/$disconnect no necesita cargar
    # todo el pool de conexiones de Neon solo para esto).
    AWS_DYNAMODB_TABLE_CONEXIONES: str = "caseritoai-ws-connections"
    # Endpoint HTTPS de gestión de la API de WebSocket (para post_to_connection).
    # Vacío por defecto: si no se configura, notificar_negocio() no hace nada
    # en vez de fallar — así el resto de la app funciona igual aunque el
    # WebSocket todavía no esté desplegado. Formato:
    # https://{api-id}.execute-api.{region}.amazonaws.com/{stage}
    WS_MANAGEMENT_ENDPOINT: str = ""

    # OpenAI
    OPENAI_API_KEY: str = ""

    # Culqi
    CULQI_PUBLIC_KEY: str = ""
    CULQI_SECRET_KEY: str = ""
    # [v2.3] Pago fuera de la app: página /pagar de la landing (enlace firmado por correo/WhatsApp)
    URL_PAGO_WEB: str = "https://caserito.hameraidata.com/pagar"
    URL_API_PUBLICA: str = "https://caseritoai.hameraidata.com"
    HORAS_ENLACE_PAGO: int = 72
    # Opcional: si se define, el webhook de Culqi debe llamarse con ?k=<este valor>
    CULQI_WEBHOOK_TOKEN: str = ""
    # [v2.3] Clave para cifrar secretos en la BD (clave secreta de Culqi). Vacía = derivada de SECRET_KEY.
    CIFRADO_SECRETOS_KEY: str = ""

    # Suscripciones - Trial
    TRIAL_DAYS: int = 7
    TRIAL_OPERATIONS_PER_DAY: int = 10

    # Suscripciones - Plan Pago
    PLAN_PRICE_CENTS: int = 2900  # S/29.00
    PLAN_NAME: str = "Plan Pro"

    # Email — recuperación de contraseña
    # Opción 1 (recomendada): Resend — resend.com, gratis 3000/mes, sin SMTP
    RESEND_API_KEY: str = ""
    # Opción 2: SMTP (Gmail con contraseña de aplicación, etc.)
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""  # "CaseritoAI <noreply@tudominio.com>"

    # CORS
    BACKEND_CORS_ORIGINS: list[str] = ["*"]

    # [v2] Migrado de `class Config` (estilo Pydantic v1, deprecado) a
    # model_config. extra="ignore": variables viejas en .env (REDIS_URL, etc.)
    # no rompen el arranque.
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True, extra="ignore")

    @model_validator(mode="after")
    def _validar_produccion(self):
        # [v2] Falla rápido y con mensaje claro en vez de arrancar con una
        # clave de firma JWT aleatoria.
        if not self.SECRET_KEY:
            if self.DEBUG:
                self.SECRET_KEY = secrets.token_urlsafe(32)
            else:
                raise ValueError(
                    "SECRET_KEY es obligatoria cuando DEBUG=false. Configúrala en "
                    "las variables de entorno de AMBAS Lambdas (caseritoai-api y "
                    "caseritoai-ws) con el MISMO valor."
                )
        elif not self.DEBUG and len(self.SECRET_KEY) < 32:
            raise ValueError("SECRET_KEY debe tener al menos 32 caracteres en producción.")
        return self


settings = Settings()
