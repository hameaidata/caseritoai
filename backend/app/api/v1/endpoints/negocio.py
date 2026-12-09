"""
Endpoints para configuración y personalización del negocio.
Permite al admin ver/actualizar clave OpenAI, límite de dispositivos, logo y colores.
"""
from sqlalchemy.exc import IntegrityError
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, field_validator
from typing import Optional
import re

from app.db.base import get_db
from app.models.usuario import Usuario
from app.models.configuracion import ConfiguracionNegocio, ConfiguracionSistema
from app.api.v1.deps import get_current_usuario

router = APIRouter(prefix="/negocio", tags=["Negocio"])

_RE_HEX = re.compile(r'^#[0-9A-Fa-f]{6}$')


class ConfiguracionNegocioUpdate(BaseModel):
    # openai_api_key deliberadamente NO esta aca — el admin del negocio
    # cliente ya no puede tocar esa clave via esta ruta, ni siquiera verla.
    # Ahora es exclusivo del desarrollador (es_superadmin), vía
    # PATCH /suscripcion/admin/negocios/{negocio_id}/openai-key en
    # suscripcion.py. Ver feedback del desarrollador (2026-07-14).
    max_dispositivos: Optional[int] = None


class ConfiguracionNegocioResponse(BaseModel):
    negocio_id: str
    openai_api_key_configurada: bool
    max_dispositivos: int
    max_dispositivos_propio: Optional[int]

    model_config = {"from_attributes": True}


# ── Personalización visual ─────────────────────────────────────────────────────

class PersonalizacionUpdate(BaseModel):
    color_primario: Optional[str] = None
    color_secundario: Optional[str] = None
    logo_base64: Optional[str] = None       # None para quitar el logo, "" también lo quita
    yape_qr_base64: Optional[str] = None    # QR Yape; "" para eliminar
    plin_qr_base64: Optional[str] = None    # QR Plin; "" para eliminar

    @field_validator('color_primario', 'color_secundario', mode='before')
    @classmethod
    def validar_hex(cls, v):
        if v is not None and v != "" and not _RE_HEX.match(v):
            raise ValueError("El color debe ser un código hex válido (ej: #3B82F6)")
        return v


class PersonalizacionResponse(BaseModel):
    color_primario: Optional[str]
    color_secundario: Optional[str]
    tiene_logo: bool
    logo_base64: Optional[str] = None
    # QR de cobro rápido para ventas
    yape_qr_base64: Optional[str] = None
    plin_qr_base64: Optional[str] = None

    model_config = {"from_attributes": True}


@router.get("/personalizacion", response_model=PersonalizacionResponse)
async def obtener_personalizacion(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Devuelve colores y logo del negocio. Incluye logo_base64 completo para mostrarlo en la app."""
    conf = await _get_or_create_conf(current_user.negocio_id, db)
    return PersonalizacionResponse(
        color_primario=conf.color_primario,
        color_secundario=conf.color_secundario,
        tiene_logo=bool(conf.logo_base64),
        logo_base64=conf.logo_base64,
        yape_qr_base64=conf.yape_qr_base64,
        plin_qr_base64=conf.plin_qr_base64,
    )


@router.patch("/personalizacion", response_model=PersonalizacionResponse)
async def actualizar_personalizacion(
    data: PersonalizacionUpdate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    """Actualiza logo, colores y QR de cobro. Solo el administrador puede modificar."""
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede personalizar el negocio")

    conf = await _get_or_create_conf(current_user.negocio_id, db)

    if data.color_primario is not None:
        conf.color_primario = data.color_primario or None
    if data.color_secundario is not None:
        conf.color_secundario = data.color_secundario or None
    if data.logo_base64 is not None:
        conf.logo_base64 = data.logo_base64 or None
    if data.yape_qr_base64 is not None:
        conf.yape_qr_base64 = data.yape_qr_base64 or None
    if data.plin_qr_base64 is not None:
        conf.plin_qr_base64 = data.plin_qr_base64 or None

    await db.commit()
    await db.refresh(conf)

    return PersonalizacionResponse(
        color_primario=conf.color_primario,
        color_secundario=conf.color_secundario,
        tiene_logo=bool(conf.logo_base64),
        logo_base64=conf.logo_base64,
        yape_qr_base64=conf.yape_qr_base64,
        plin_qr_base64=conf.plin_qr_base64,
    )


# ── Configuración técnica ──────────────────────────────────────────────────────

@router.get("/configuracion", response_model=ConfiguracionNegocioResponse)
async def obtener_configuracion(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    conf = await _get_or_create_conf(current_user.negocio_id, db)
    sistema = await _get_sistema(db)
    max_efectivo = conf.max_dispositivos if conf.max_dispositivos is not None else sistema.max_dispositivos_por_negocio
    return ConfiguracionNegocioResponse(
        negocio_id=str(current_user.negocio_id),
        openai_api_key_configurada=bool(conf.openai_api_key),
        max_dispositivos=max_efectivo,
        max_dispositivos_propio=conf.max_dispositivos,
    )


@router.patch("/configuracion", response_model=ConfiguracionNegocioResponse)
async def actualizar_configuracion(
    data: ConfiguracionNegocioUpdate,
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede modificar la configuración")

    conf = await _get_or_create_conf(current_user.negocio_id, db)
    sistema = await _get_sistema(db)

    if data.max_dispositivos is not None:
        # [v2.1] El límite de dispositivos lo fija el PLAN pagado (suscripcion.py
        # /pagar). Antes cualquier administrador de negocio podía subírselo a
        # mano y saltarse el plan; ahora solo el superadmin de la plataforma.
        if not current_user.es_superadmin:
            raise HTTPException(status_code=403, detail="El número de dispositivos lo define tu plan. Cámbialo desde Suscripción.")
        if data.max_dispositivos < 1:
            raise HTTPException(status_code=400, detail="El mínimo de dispositivos es 1")
        conf.max_dispositivos = data.max_dispositivos

    await db.commit()
    await db.refresh(conf)

    max_efectivo = conf.max_dispositivos if conf.max_dispositivos is not None else sistema.max_dispositivos_por_negocio
    return ConfiguracionNegocioResponse(
        negocio_id=str(current_user.negocio_id),
        openai_api_key_configurada=bool(conf.openai_api_key),
        max_dispositivos=max_efectivo,
        max_dispositivos_propio=conf.max_dispositivos,
    )


# ── Helpers ────────────────────────────────────────────────────────────────────

async def _get_or_create_conf(negocio_id, db: AsyncSession) -> ConfiguracionNegocio:
    result = await db.execute(
        select(ConfiguracionNegocio).where(ConfiguracionNegocio.negocio_id == negocio_id)
    )
    conf = result.scalar_one_or_none()
    if not conf:
        conf = ConfiguracionNegocio(negocio_id=negocio_id)
        db.add(conf)
        await db.flush()
    return conf


async def _get_sistema(db: AsyncSession) -> ConfiguracionSistema:
    result = await db.execute(select(ConfiguracionSistema).where(ConfiguracionSistema.id == 1))
    sistema = result.scalar_one_or_none()
    if not sistema:
        sistema = ConfiguracionSistema()
    return sistema


# ── [v2.1] Datos fiscales (para los reportes contables) ─────────────────────
# [APRENDE] Van en la cabecera de cada reporte para el contador. El régimen
# decide si el registro de ventas desagrega IGV (NRUS no lo hace).

from app.models.negocio import Negocio  # noqa: E402

REGIMENES_VALIDOS = ("NRUS", "RER", "MYPE", "GENERAL")


class DatosFiscales(BaseModel):
    ruc: Optional[str] = None
    direccion: Optional[str] = None
    regimen_tributario: Optional[str] = None
    # Solo lectura (los da el servidor):
    tipo_contribuyente: Optional[str] = None  # "Persona jurídica" / "Persona natural"…
    pais: Optional[str] = None                # PE, CL, BO o CO (se elige al registrarse)
    etiqueta_id: Optional[str] = None         # RUC, RUT o NIT

    @field_validator("ruc")
    @classmethod
    def _ruc(cls, v):
        # [v2.1] Se valida en el endpoint con el país del negocio (mismo validador que el registro).
        v = (v or "").strip()
        return v or None

    @field_validator("direccion")
    @classmethod
    def _direccion(cls, v):
        v = (v or "").strip()
        return v[:200] or None

    @field_validator("regimen_tributario")
    @classmethod
    def _regimen(cls, v):
        v = (v or "").strip().upper()
        if not v:
            return None
        if v not in REGIMENES_VALIDOS:
            raise ValueError("Régimen inválido: usa NRUS, RER, MYPE o GENERAL")
        return v


def _fiscales(n) -> "DatosFiscales":
    from app.services.identidad_fiscal import etiqueta, tipo_contribuyente
    return DatosFiscales(ruc=n.ruc, direccion=n.direccion, regimen_tributario=n.regimen_tributario,
                         tipo_contribuyente=tipo_contribuyente(n.ruc, n.pais), pais=n.pais or "PE",
                         etiqueta_id=etiqueta(n.pais))


@router.get("/datos-fiscales", response_model=DatosFiscales)
async def obtener_datos_fiscales(current_user: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    n = (await db.execute(select(Negocio).where(Negocio.id == current_user.negocio_id))).scalar_one()
    return _fiscales(n)


@router.patch("/datos-fiscales", response_model=DatosFiscales)
async def actualizar_datos_fiscales(data: DatosFiscales, current_user: Usuario = Depends(get_current_usuario),
                                    db: AsyncSession = Depends(get_db)):
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador puede modificar los datos fiscales")
    n = (await db.execute(select(Negocio).where(Negocio.id == current_user.negocio_id))).scalar_one()
    from app.services.identidad_fiscal import etiqueta, validar_id_fiscal
    cambios = data.model_dump(exclude_unset=True)
    for solo_lectura in ("tipo_contribuyente", "pais", "etiqueta_id"):
        cambios.pop(solo_lectura, None)
    et = etiqueta(n.pais)
    repetido = f"Ese {et} ya está registrado en otro negocio de CaseritoAI"
    if "ruc" in cambios:
        nuevo = cambios["ruc"]
        if nuevo is None:
            if n.ruc:
                raise HTTPException(status_code=400, detail=f"El {et} es obligatorio: no se puede quitar")
        else:
            try:
                nuevo = cambios["ruc"] = validar_id_fiscal(nuevo, n.pais or "PE")[0]
            except ValueError as e:
                raise HTTPException(status_code=422, detail=str(e)) from None
            if nuevo != n.ruc and (await db.execute(select(Negocio.id).where(
                    Negocio.pais == n.pais, Negocio.ruc == nuevo, Negocio.id != n.id))).first():
                raise HTTPException(status_code=409, detail=repetido)
    for campo, valor in cambios.items():
        setattr(n, campo, valor)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail=repetido) from None
    return _fiscales(n)
