import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, Boolean, ForeignKey, func, text, Index
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class TokenRecuperacion(Base):
    """
    Código de 6 dígitos para recuperación de contraseña.
    Solo se crea para usuarios administradores activos.

    Flujo:
      1. Admin pide recuperación con su email → se genera código + se envía por email
      2. Admin ingresa código + nueva contraseña → se valida y actualiza
      3. El código se marca como usado y se cierran TODAS las sesiones del admin

    Seguridad:
      - El código se almacena hasheado (SHA-256), nunca en texto plano
      - Expira a los 15 minutos
      - Solo puede usarse una vez (usado=True)
      - Se pueden crear varios tokens; solo el más reciente no-usado es válido
    """
    __tablename__ = "tokens_recuperacion"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), index=True)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"), index=True)

    # Almacenamos el hash SHA-256 del código (nunca el código en claro)
    codigo_hash: Mapped[str] = mapped_column(String(64), index=True)

    # Estado
    usado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        # Índice compuesto para buscar el token válido de un usuario rápidamente
        Index("ix_tokens_rec_usuario_usado", "usuario_id", "usado"),
    )
