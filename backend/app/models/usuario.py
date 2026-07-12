import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, Boolean, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"))
    nombre: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    es_admin: Mapped[bool] = mapped_column(Boolean, default=True)
    # Distinto de es_admin: es_admin es "administrador de SU negocio" (un
    # dueño de bodega cliente). es_superadmin es "dueño de la plataforma
    # CaseritoAI" (Hamer) — el único que puede ver/editar ConfiguracionSistema
    # (claves de Culqi, fallback de OpenAI, precios de planes). Por defecto
    # false para todos; se activa a mano solo para la cuenta del desarrollador
    # (ver migración 0006).
    es_superadmin: Mapped[bool] = mapped_column(Boolean, default=False)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    negocio: Mapped["Negocio"] = relationship("Negocio", back_populates="usuarios")
