import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import String, DateTime, Boolean, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


class Negocio(Base):
    __tablename__ = "negocios"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(200))
    celular: Mapped[str] = mapped_column(String(20))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    # [v2] Política de Google Play (eliminación de cuenta): si no es None, el
    # negocio pidió eliminarse y se purgará en esta fecha (30 días de gracia).
    eliminacion_programada_para: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    usuarios: Mapped[list["Usuario"]] = relationship("Usuario", back_populates="negocio")
    clientes: Mapped[list["Cliente"]] = relationship("Cliente", back_populates="negocio")
    proveedores: Mapped[list["Proveedor"]] = relationship("Proveedor", back_populates="negocio")
    suscripcion: Mapped["Suscripcion"] = relationship("Suscripcion", back_populates="negocio", uselist=False)
    configuracion: Mapped["ConfiguracionNegocio"] = relationship("ConfiguracionNegocio", back_populates="negocio", uselist=False)
