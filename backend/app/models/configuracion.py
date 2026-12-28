import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, Date, Integer, Boolean, Text, ForeignKey, func, text, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.cifrado import SecretoCifrado
from app.db.base import Base


class ConfiguracionSistema(Base):
    """
    Singleton: solo debe existir UN registro.
    Almacena claves de pago y parámetros de trial/plan.
    Se inicializa con valores del .env al arrancar si no existe.
    """
    __tablename__ = "configuracion_sistema"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)

    # Culqi — claves del dueño del sistema (Hamer)
    culqi_public_key: Mapped[str] = mapped_column(String(200), default="pk_test_...")
    culqi_secret_key: Mapped[str] = mapped_column(SecretoCifrado(600), default="sk_test_...")   # [v2.3] cifrada en la BD

    # Trial por negocio
    trial_days: Mapped[int] = mapped_column(Integer, default=7)
    trial_operations_per_day: Mapped[int] = mapped_column(Integer, default=10)

    # Plan
    plan_price_cents: Mapped[int] = mapped_column(Integer, default=2900)   # S/29.00
    plan_name: Mapped[str] = mapped_column(String(100), default="Plan Pro")

    # Límite de dispositivos por negocio (default global)
    max_dispositivos_por_negocio: Mapped[int] = mapped_column(Integer, default=3)

    # OpenAI — clave global de Hamer (fallback si el negocio no pone la suya)
    openai_api_key: Mapped[str] = mapped_column(SecretoCifrado(600), default="")   # [v2.3] cifrada en la BD

    # Planes por cantidad de dispositivos (precio en céntimos de sol).
    # Calibrados según el mercado objetivo real (bodegas/tiendas familiares como
    # núcleo, locales de 3-5 personas, empresas de 10+) y el costo real de la
    # API de OpenAI a volúmenes de venta reales (~300-500 ventas/día por
    # dispositivo) — ver ANALISIS_ESTADO_Y_PRECIOS.md para el cálculo completo.
    plan_1_dispositivo_cents: Mapped[int] = mapped_column(Integer, default=3990)    # S/39.90 — Bodega Familiar
    plan_3_dispositivos_cents: Mapped[int] = mapped_column(Integer, default=9990)   # S/99.90 — Local (3 disp.)
    plan_5_dispositivos_cents: Mapped[int] = mapped_column(Integer, default=15990)  # S/159.90 — Local (5 disp.)
    plan_10_dispositivos_cents: Mapped[int] = mapped_column(Integer, default=28990) # S/289.90 — Empresa

    # [v2.1] Los precios plan_*_cents y culqi_* de arriba quedan SOLO como
    # respaldo histórico: la fuente de verdad ahora son las tablas `planes` y
    # `cuentas_culqi` (app/models/plan.py, migración 0014).
    # Modelos de OpenAI en uso: se cambian desde la app sin desplegar (OpenAI
    # apaga gpt-4o/gpt-4o-mini el 14-ene-2027 y whisper-1 el 26-feb-2027).
    modelo_transcripcion: Mapped[str] = mapped_column(String(60), default="gpt-transcribe", server_default="gpt-transcribe")
    modelo_interpretacion: Mapped[str] = mapped_column(String(60), default="gpt-4o-mini", server_default="gpt-4o-mini")
    # Plan que se activa COMPLETO durante la prueba gratuita (dispositivos y
    # minutos de voz). Al terminar la prueba se corta y se ofrece el plan.
    trial_plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("planes.id"), nullable=True)
    # [v2.2] Prueba gratuita (migración 0024): 7 días, voz con tope y premio por uso
    trial_minutos_voz: Mapped[int] = mapped_column(Integer, default=60, server_default="60")          # 0 = ilimitada
    trial_bonus_dias: Mapped[int] = mapped_column(Integer, default=7, server_default="7")             # 0 = sin premio
    trial_bonus_ventas: Mapped[int] = mapped_column(Integer, default=20, server_default="20")
    trial_bonus_productos: Mapped[int] = mapped_column(Integer, default=10, server_default="10")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ConfiguracionNegocio(Base):
    """
    Una fila por negocio. Almacena la clave de OpenAI propia del negocio
    y el límite de dispositivos que puede usar simultáneamente.
    Se crea automáticamente al registrar el negocio.
    """
    __tablename__ = "configuracion_negocio"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), unique=True, index=True)

    # Clave OpenAI propia del negocio (requerida para usar voz/IA)
    openai_api_key: Mapped[str] = mapped_column(SecretoCifrado(600), nullable=True)   # [v2.3] cifrada en la BD

    # Cuántos dispositivos pueden usar la cuenta al mismo tiempo
    # None = usar el default de ConfiguracionSistema.max_dispositivos_por_negocio
    max_dispositivos: Mapped[int] = mapped_column(Integer, nullable=True)
    # [v2.1] Último dispositivo rechazado por el límite del plan (se muestra en
    # el panel) y cuándo se mandó el último correo de alerta. Migración 0013.
    intento_bloqueado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    intento_bloqueado_detalle: Mapped[str] = mapped_column(String(200), nullable=True)
    alerta_dispositivos_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    # [v2.2] Lectura de boletas/facturas desde foto o PDF con IA: servicio adicional
    # fuera del plan. Lo activa el superadmin, con un cupo de documentos al mes.
    lectura_documentos_activa: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    lectura_documentos_cupo: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    lectura_documentos_solicitada_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    # [v2.2] Quién pidió el servicio y su mensaje (migración 0025)
    lectura_documentos_solicitante: Mapped[str] = mapped_column(String(200), nullable=True)
    lectura_documentos_mensaje: Mapped[str] = mapped_column(String(500), nullable=True)
    # [v2.2] Compras e inventario (solo 3 opciones, las cambia el administrador)
    compras_alerta_perdida: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    compras_productos_nuevos: Mapped[str] = mapped_column(String(10), default="BLOQUEADOS", server_default="BLOQUEADOS")  # o PREGUNTAR
    compras_pedir_precio: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))

    # Personalización visual del negocio (el admin la configura desde el panel)
    color_primario: Mapped[str] = mapped_column(String(7), nullable=True)    # hex, p.ej. "#3B82F6"
    color_secundario: Mapped[str] = mapped_column(String(7), nullable=True)  # hex, p.ej. "#10B981"
    logo_base64: Mapped[str] = mapped_column(Text, nullable=True)            # imagen en base64 (JPEG/PNG comprimida)

    # QR de cobro para ventas rápidas (el admin sube los QR de su Yape/Plin)
    yape_qr_base64: Mapped[str] = mapped_column(Text, nullable=True)         # QR Yape del negocio
    plin_qr_base64: Mapped[str] = mapped_column(Text, nullable=True)         # QR Plin del negocio

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    negocio: Mapped["Negocio"] = relationship("Negocio", back_populates="configuracion")


class SesionUsuario(Base):
    """
    Una fila por sesión activa. El token JWT se almacena hasheado.
    Permite revocar sesiones individuales o ver dispositivos conectados.
    """
    __tablename__ = "sesiones_usuario"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    usuario_id: Mapped[uuid.UUID] = mapped_column(index=True)
    negocio_id: Mapped[uuid.UUID] = mapped_column(index=True)

    # Hash SHA-256 del JWT (no guardamos el token en claro)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)

    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    dispositivo: Mapped[str] = mapped_column(String(200), nullable=True)   # "Android / Expo Go"
    ip_address: Mapped[str] = mapped_column(String(50), nullable=True)
    # [v2.1] Huella del teléfono (Android ID con hash, header X-Device-Id). El
    # límite del plan cuenta dispositivos distintos, no sesiones. Migración 0012.
    device_id: Mapped[str] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        # Índice compuesto para acelerar la consulta más frecuente: sesiones activas del negocio
        Index("ix_sesiones_negocio_activo", "negocio_id", "activo"),
        # Índice para buscar sesiones de un usuario específico
        Index("ix_sesiones_usuario_activo", "usuario_id", "activo"),
    )


class ActividadDiaria(Base):
    """[v2.2] Minutos de uso de la app por usuario y día (hora de Lima), para las
    estadísticas del superadmin. Se suma con cada petición autenticada, como
    máximo una escritura por minuto por usuario (app/services/actividad.py)."""
    __tablename__ = "actividad_diaria"

    usuario_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    fecha: Mapped[datetime] = mapped_column(Date, primary_key=True)
    negocio_id: Mapped[uuid.UUID] = mapped_column(index=True)
    minutos: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    peticiones: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    ultimo_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_actividad_negocio_fecha", "negocio_id", "fecha"),)
