import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import String, DateTime, Boolean, Index, func, text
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
    # [v2.1] Datos fiscales para los reportes contables (migración 0011).
    # regimen_tributario: NRUS | RER | MYPE | GENERAL (None = no indicado).
    # [v2.1] RUC (PE) / RUT (CL) / NIT (CO, BO), normalizado (app/services/identidad_fiscal.py)
    ruc: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    pais: Mapped[str] = mapped_column(String(2), default="PE", server_default="PE")
    direccion: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    regimen_tributario: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # [v2.1] Un número fiscal solo puede pertenecer a un negocio dentro de su país (migraciones 0016 y 0017).
    __table_args__ = (Index("ux_negocios_pais_ruc", "pais", "ruc", unique=True, postgresql_where=text("ruc is not null")),)

    # Relationships
    usuarios: Mapped[list["Usuario"]] = relationship("Usuario", back_populates="negocio")
    clientes: Mapped[list["Cliente"]] = relationship("Cliente", back_populates="negocio")
    proveedores: Mapped[list["Proveedor"]] = relationship("Proveedor", back_populates="negocio")
    suscripcion: Mapped["Suscripcion"] = relationship("Suscripcion", back_populates="negocio", uselist=False)
    configuracion: Mapped["ConfiguracionNegocio"] = relationship("ConfiguracionNegocio", back_populates="negocio", uselist=False)
