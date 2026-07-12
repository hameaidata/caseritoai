from pydantic_settings import BaseSettings
from typing import Optional
import secrets


class Settings(BaseSettings):
    # App
    APP_NAME: str = "CaseritoAI"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    SECRET_KEY: str = secrets.token_urlsafe(32)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://user:password@localhost:5432/caseritoai"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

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

    # Suscripciones - Trial
    TRIAL_DAYS: int = 14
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

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
