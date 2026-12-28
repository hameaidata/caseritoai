"""
[v2.1] Control de planes, cuentas Culqi, modelos de IA y consumo.

  Superadmin (dueño de CaseritoAI):
    GET/POST/PATCH  /sistema/planes
    GET/POST/PATCH  /sistema/cuentas-culqi      (la clave secreta nunca vuelve completa)
    GET/PATCH       /sistema/modelos-ia         (precios de OpenAI para costear)
    GET/PATCH       /sistema/ia                 (modelos en uso y plan de la prueba gratuita)
    GET             /sistema/consumo-ia         (por negocio: minutos, costo IA, ingreso, margen)
  Negocio (cualquier usuario):
    GET             /suscripcion/consumo-voz    (minutos usados / incluidos de su plan)
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_usuario
from app.core.config import settings
from app.db.base import get_db
from app.models.negocio import Negocio
from app.models.plan import ConsumoIA, CuentaCulqi, ModeloIA, ParametrosPrecio, Plan
from app.models.suscripcion import PagoSuscripcion, Suscripcion
from app.models.usuario import Usuario
from app.services import planes_service

router = APIRouter(tags=["Planes"])


def _solo_superadmin(u: Usuario) -> None:
    if not u.es_superadmin:
        raise HTTPException(status_code=403, detail="Solo el administrador de CaseritoAI puede hacer esto")


# ── Esquemas ─────────────────────────────────────────────────────────────────

class PlanIn(BaseModel):
    codigo: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9-]+$")
    nombre: str = Field(min_length=2, max_length=100)
    descripcion: Optional[str] = Field(default=None, max_length=500)
    dispositivos: int = Field(ge=1, le=500)
    precio_cents: int = Field(gt=0, le=10_000_000)
    duracion_dias: int = Field(default=30, ge=1, le=366)
    minutos_voz_mes: int = Field(ge=0, le=1_000_000)
    cuenta_culqi_id: UUID
    activo: bool = True
    destacado: bool = False
    orden: int = 0
    precio_automatico: bool = False   # true: precio_cents lo calcula la base de datos


class PlanPatch(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=2, max_length=100)
    descripcion: Optional[str] = Field(default=None, max_length=500)
    dispositivos: Optional[int] = Field(default=None, ge=1, le=500)
    precio_cents: Optional[int] = Field(default=None, gt=0, le=10_000_000)
    duracion_dias: Optional[int] = Field(default=None, ge=1, le=366)
    minutos_voz_mes: Optional[int] = Field(default=None, ge=0, le=1_000_000)
    cuenta_culqi_id: Optional[UUID] = None
    activo: Optional[bool] = None
    destacado: Optional[bool] = None
    orden: Optional[int] = None
    precio_automatico: Optional[bool] = None


class ParametrosPatch(BaseModel):
    tipo_cambio: Optional[Decimal] = Field(default=None, gt=0, le=100)
    segundos_por_comando: Optional[Decimal] = Field(default=None, gt=0, le=600)
    tokens_entrada: Optional[int] = Field(default=None, ge=0, le=100000)
    tokens_salida: Optional[int] = Field(default=None, ge=0, le=100000)
    retencion_no_domiciliados: Optional[Decimal] = Field(default=None, ge=0, lt=1)
    igv: Optional[Decimal] = Field(default=None, ge=0, lt=1)
    culqi_pct: Optional[Decimal] = Field(default=None, ge=0, lt=1)
    culqi_fijo_cents: Optional[int] = Field(default=None, ge=0, le=10000)
    renta: Optional[Decimal] = Field(default=None, ge=0, lt=1)
    costo_fijo_mensual_cents: Optional[int] = Field(default=None, ge=0, le=100_000_000)
    clientes_estimados: Optional[int] = Field(default=None, ge=1, le=1_000_000)
    uso_minutos: Optional[Decimal] = Field(default=None, ge=0, le=1)
    margen_objetivo: Optional[Decimal] = Field(default=None, ge=0, lt=1)
    cargo_por_dispositivo_cents: Optional[int] = Field(default=None, ge=0, le=1_000_000)


class CuentaIn(BaseModel):
    nombre: str = Field(min_length=2, max_length=100)
    modo: str = Field(pattern=r"^(test|live)$")
    public_key: str = Field(pattern=r"^pk_(test|live)_[A-Za-z0-9]+$")
    secret_key: Optional[str] = Field(default=None, pattern=r"^sk_(test|live)_[A-Za-z0-9]+$")
    activa: bool = True


class CuentaPatch(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=2, max_length=100)
    modo: Optional[str] = Field(default=None, pattern=r"^(test|live)$")
    public_key: Optional[str] = Field(default=None, pattern=r"^pk_(test|live)_[A-Za-z0-9]+$")
    # Solo se reemplaza si viene; nunca se devuelve completa. Formato Culqi
    # obligatorio: así no se puede volver a guardar por error otra clave (OpenAI).
    secret_key: Optional[str] = Field(default=None, pattern=r"^sk_(test|live)_[A-Za-z0-9]+$")
    activa: Optional[bool] = None


class ModeloPatch(BaseModel):
    usd_por_minuto: Optional[Decimal] = Field(default=None, ge=0)
    usd_entrada_millon: Optional[Decimal] = Field(default=None, ge=0)
    usd_salida_millon: Optional[Decimal] = Field(default=None, ge=0)
    se_apaga_el: Optional[date] = None
    nota: Optional[str] = Field(default=None, max_length=200)


class ModeloIn(ModeloPatch):
    modelo: str = Field(min_length=2, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    tipo: str = Field(pattern=r"^(transcripcion|texto)$")


class IAPatch(BaseModel):
    modelo_transcripcion: Optional[str] = None
    modelo_interpretacion: Optional[str] = None
    trial_plan_id: Optional[UUID] = None
    # [v2.2] Prueba gratuita (aplica a los negocios que se registren desde ahora)
    trial_dias: Optional[int] = Field(None, ge=1, le=60)
    trial_minutos_voz: Optional[int] = Field(None, ge=0, le=10000)        # 0 = ilimitada
    trial_bonus_dias: Optional[int] = Field(None, ge=0, le=60)            # 0 = sin premio
    trial_bonus_ventas: Optional[int] = Field(None, ge=0, le=10000)
    trial_bonus_productos: Optional[int] = Field(None, ge=0, le=10000)


def _plan_out(p: Plan) -> dict:
    return {
        "id": str(p.id), "codigo": p.codigo, "nombre": p.nombre, "descripcion": p.descripcion,
        "dispositivos": p.dispositivos, "precio_cents": p.precio_cents, "duracion_dias": p.duracion_dias,
        "minutos_voz_mes": p.minutos_voz_mes, "cuenta_culqi_id": str(p.cuenta_culqi_id),
        "cuenta_culqi_nombre": p.cuenta_culqi.nombre if p.cuenta_culqi else None,
        "activo": p.activo, "destacado": p.destacado, "orden": p.orden,
        "precio_automatico": p.precio_automatico,
    }


def _cuenta_out(c: CuentaCulqi) -> dict:
    return {
        "id": str(c.id), "nombre": c.nombre, "modo": c.modo, "public_key": c.public_key,
        "secret_key": planes_service.enmascarar(c.secret_key),
        "secret_configurada": bool(c.secret_key), "activa": c.activa,
    }


def _modelo_out(m: ModeloIA) -> dict:
    f = (lambda v: float(v) if v is not None else None)
    return {"modelo": m.modelo, "tipo": m.tipo, "usd_por_minuto": f(m.usd_por_minuto),
            "usd_entrada_millon": f(m.usd_entrada_millon), "usd_salida_millon": f(m.usd_salida_millon),
            "se_apaga_el": m.se_apaga_el, "nota": m.nota}


async def _cuenta_existente(db: AsyncSession, cuenta_id) -> CuentaCulqi:
    c = (await db.execute(select(CuentaCulqi).where(CuentaCulqi.id == cuenta_id))).scalar_one_or_none()
    if c is None:
        raise HTTPException(status_code=400, detail="La cuenta Culqi elegida no existe")
    return c


# ── Planes ───────────────────────────────────────────────────────────────────

@router.get("/sistema/planes")
async def listar_planes(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    planes = (await db.execute(select(Plan).order_by(Plan.orden, Plan.precio_cents))).scalars().all()
    return [_plan_out(p) for p in planes]


@router.post("/sistema/planes", status_code=201)
async def crear_plan(data: PlanIn, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    await _cuenta_existente(db, data.cuenta_culqi_id)
    if (await db.execute(select(Plan.id).where(Plan.codigo == data.codigo))).first():
        raise HTTPException(status_code=400, detail="Ya existe un plan con ese código")
    p = Plan(**data.model_dump())
    db.add(p)
    await _commit_precio(db)
    await db.refresh(p)  # el precio pudo calcularlo el trigger
    return _plan_out(p)


async def _commit_precio(db: AsyncSession) -> None:
    """Commit que traduce el error del trigger de precio a un mensaje claro."""
    try:
        await db.commit()
    except DBAPIError as e:
        await db.rollback()
        if "margen objetivo" in str(e) or "parametros_precio" in str(e):
            raise HTTPException(status_code=400, detail="Con estos costos el margen objetivo es imposible: bájalo en Fórmula de precio")
        raise


@router.patch("/sistema/planes/{plan_id}")
async def editar_plan(plan_id: UUID, data: PlanPatch, u: Usuario = Depends(get_current_usuario),
                      db: AsyncSession = Depends(get_db)):
    """Los cambios aplican a las NUEVAS compras y renovaciones: quien ya pagó
    conserva el precio y los minutos de su ciclo actual."""
    _solo_superadmin(u)
    p = await planes_service.plan_por_id(db, plan_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Plan no encontrado")
    cambios = data.model_dump(exclude_none=True)
    if "cuenta_culqi_id" in cambios:
        await _cuenta_existente(db, cambios["cuenta_culqi_id"])
    if cambios.get("activo") is False:
        cfg = await planes_service.config(db)
        if cfg and cfg.trial_plan_id == p.id:
            raise HTTPException(status_code=400, detail="Es el plan de la prueba gratuita: elige otro plan de prueba antes de desactivarlo")
        otros = (await db.execute(select(func.count()).select_from(Plan).where(Plan.activo == True, Plan.id != p.id))).scalar_one()  # noqa: E712
        if otros == 0:
            raise HTTPException(status_code=400, detail="Debe quedar al menos un plan activo a la venta")
    for k, v in cambios.items():
        setattr(p, k, v)
    await _commit_precio(db)
    await db.refresh(p)
    return _plan_out(p)


# ── Fórmula de precio automático ─────────────────────────────────────────────

def _param_out(pr: ParametrosPrecio) -> dict:
    return {c: (float(getattr(pr, c)) if isinstance(getattr(pr, c), Decimal) else getattr(pr, c))
            for c in ParametrosPatch.model_fields}


@router.get("/sistema/parametros-precio")
async def obtener_parametros(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    pr = (await db.execute(select(ParametrosPrecio).where(ParametrosPrecio.id == 1))).scalar_one_or_none()
    if pr is None:
        raise HTTPException(status_code=404, detail="Faltan los parámetros de precio (migración 0015)")
    return _param_out(pr)


@router.patch("/sistema/parametros-precio")
async def editar_parametros(data: ParametrosPatch, u: Usuario = Depends(get_current_usuario),
                            db: AsyncSession = Depends(get_db)):
    """Al guardar, la base de datos recalcula los planes con precio automático."""
    _solo_superadmin(u)
    pr = (await db.execute(select(ParametrosPrecio).where(ParametrosPrecio.id == 1))).scalar_one_or_none()
    if pr is None:
        raise HTTPException(status_code=404, detail="Faltan los parámetros de precio (migración 0015)")
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(pr, k, v)
    await _commit_precio(db)
    await db.refresh(pr)
    return _param_out(pr)


@router.get("/sistema/precio-simulado")
async def precio_simulado(dispositivos: int, minutos: int, u: Usuario = Depends(get_current_usuario),
                          db: AsyncSession = Depends(get_db)):
    """Precio que tendría un plan con esos dispositivos y minutos (sin guardar nada)."""
    _solo_superadmin(u)
    if dispositivos < 1 or minutos < 0:
        raise HTTPException(status_code=400, detail="Dispositivos debe ser 1 o más y minutos 0 o más")
    try:
        cents = (await db.execute(text("select calcular_precio_plan_cents(:d, :m)"),
                                  {"d": dispositivos, "m": minutos})).scalar_one()
    except DBAPIError:
        await db.rollback()
        raise HTTPException(status_code=400, detail="Con estos costos el margen objetivo es imposible")
    return {"dispositivos": dispositivos, "minutos_voz_mes": minutos, "precio_cents": cents}


# ── Cuentas Culqi ────────────────────────────────────────────────────────────

@router.get("/sistema/cuentas-culqi")
async def listar_cuentas(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    return [_cuenta_out(c) for c in (await db.execute(select(CuentaCulqi).order_by(CuentaCulqi.created_at))).scalars().all()]


@router.post("/sistema/cuentas-culqi", status_code=201)
async def crear_cuenta(data: CuentaIn, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    _validar_modo(data.modo, data.public_key, data.secret_key)
    c = CuentaCulqi(**data.model_dump())
    db.add(c)
    await db.commit()
    return _cuenta_out(c)


@router.patch("/sistema/cuentas-culqi/{cuenta_id}")
async def editar_cuenta(cuenta_id: UUID, data: CuentaPatch, u: Usuario = Depends(get_current_usuario),
                        db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    c = await _cuenta_existente(db, cuenta_id)
    cambios = data.model_dump(exclude_none=True)
    _validar_modo(cambios.get("modo", c.modo), cambios.get("public_key", c.public_key), cambios.get("secret_key"))
    for k, v in cambios.items():
        setattr(c, k, v)
    await db.commit()
    return _cuenta_out(c)


@router.get("/sistema/webhook-culqi")
async def webhook_culqi_url(request: Request, u: Usuario = Depends(get_current_usuario)):
    """[v2.3] URL del webhook (con su clave) para pegarla en CulqiPanel → eventos
    charge.creation.succeeded. Solo el superadmin la ve."""
    _solo_superadmin(u)
    from app.api.v1.endpoints.pagos_web import url_webhook
    return {"url": url_webhook(settings.URL_API_PUBLICA), "evento": "charge.creation.succeeded"}


def _validar_modo(modo: str, pk: Optional[str], sk: Optional[str]) -> None:
    """Llaves de prueba y de producción no se mezclan en una misma cuenta."""
    for k in (pk, sk):
        if k and f"_{modo}_" not in k[:8]:
            raise HTTPException(status_code=400, detail=f"Las llaves deben ser de {modo} (pk_{modo}_… / sk_{modo}_…)")


# ── Modelos de IA y configuración ────────────────────────────────────────────

@router.get("/sistema/modelos-ia")
async def listar_modelos(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    return [_modelo_out(m) for m in (await db.execute(select(ModeloIA).order_by(ModeloIA.tipo, ModeloIA.modelo))).scalars().all()]


@router.post("/sistema/modelos-ia", status_code=201)
async def crear_modelo(data: ModeloIn, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    if (await db.execute(select(ModeloIA).where(ModeloIA.modelo == data.modelo))).scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Ese modelo ya está registrado")
    m = ModeloIA(**data.model_dump())
    db.add(m)
    await db.commit()
    return _modelo_out(m)


@router.patch("/sistema/modelos-ia/{modelo}")
async def editar_modelo(modelo: str, data: ModeloPatch, u: Usuario = Depends(get_current_usuario),
                        db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    m = (await db.execute(select(ModeloIA).where(ModeloIA.modelo == modelo))).scalar_one_or_none()
    if m is None:
        raise HTTPException(status_code=404, detail="Modelo no registrado")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(m, k, v)
    await db.commit()
    return _modelo_out(m)


@router.get("/sistema/ia")
async def obtener_ia(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    cfg = await planes_service.config(db)
    return {
        "modelo_transcripcion": cfg.modelo_transcripcion if cfg else "whisper-1",
        "modelo_interpretacion": cfg.modelo_interpretacion if cfg else "gpt-4o-mini",
        "trial_plan_id": str(cfg.trial_plan_id) if cfg and cfg.trial_plan_id else None,
        "trial_dias": cfg.trial_days if cfg else None,
        "trial_minutos_voz": cfg.trial_minutos_voz if cfg else None,
        "trial_bonus_dias": cfg.trial_bonus_dias if cfg else None,
        "trial_bonus_ventas": cfg.trial_bonus_ventas if cfg else None,
        "trial_bonus_productos": cfg.trial_bonus_productos if cfg else None,
    }


@router.patch("/sistema/ia")
async def editar_ia(data: IAPatch, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_superadmin(u)
    cfg = await planes_service.config(db)
    if cfg is None:
        raise HTTPException(status_code=400, detail="Falta la configuración del sistema")
    modelos = {m.modelo: m for m in (await db.execute(select(ModeloIA))).scalars().all()}
    for campo, tipo in (("modelo_transcripcion", "transcripcion"), ("modelo_interpretacion", "texto")):
        v = getattr(data, campo)
        if v is not None:
            if v not in modelos or modelos[v].tipo != tipo:
                raise HTTPException(status_code=400, detail=f"{v} no está registrado como modelo de {tipo}")
            setattr(cfg, campo, v)
    if data.trial_plan_id is not None:
        p = await planes_service.plan_por_id(db, data.trial_plan_id)
        if p is None or not p.activo:
            raise HTTPException(status_code=400, detail="El plan de prueba debe existir y estar activo")
        cfg.trial_plan_id = p.id
    if data.trial_dias is not None:
        cfg.trial_days = data.trial_dias
    for campo in ("trial_minutos_voz", "trial_bonus_dias", "trial_bonus_ventas", "trial_bonus_productos"):
        if getattr(data, campo) is not None:
            setattr(cfg, campo, getattr(data, campo))
    await db.commit()
    return await obtener_ia(u, db)


# ── Consumo ──────────────────────────────────────────────────────────────────

@router.get("/suscripcion/consumo-voz")
async def consumo_voz(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """Minutos de voz usados e incluidos en el plan del negocio (periodo actual)."""
    return (await planes_service.cupo_voz(db, u.negocio_id)).a_dict()


@router.get("/sistema/consumo-ia")
async def consumo_ia(desde: Optional[date] = None, hasta: Optional[date] = None, tipo_cambio: float = 3.48,
                     u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """Rentabilidad por negocio en el rango (por defecto, el mes actual):
    minutos de voz, costo de IA (USD y S/), lo cobrado y el margen tras la IA."""
    _solo_superadmin(u)
    hoy = date.today()
    desde = desde or hoy.replace(day=1)
    hasta = hasta or hoy
    if hasta < desde or (hasta - desde).days > 400:
        raise HTTPException(status_code=400, detail="Rango de fechas inválido (máximo 400 días)")
    t0 = datetime.combine(desde, time.min, tzinfo=timezone.utc)
    t1 = datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=timezone.utc)

    consumo = {r.negocio_id: r for r in (await db.execute(
        select(ConsumoIA.negocio_id,
               func.sum(ConsumoIA.segundos_audio).label("seg"),
               func.sum(ConsumoIA.tokens_entrada + ConsumoIA.tokens_salida).label("tokens"),
               func.sum(ConsumoIA.costo_usd).label("usd"),
               func.count().label("usos"))
        .where(ConsumoIA.created_at >= t0, ConsumoIA.created_at < t1, ConsumoIA.clave_propia == False)  # noqa: E712
        .group_by(ConsumoIA.negocio_id))).all()}
    cobrado = {r.negocio_id: r.cents for r in (await db.execute(
        select(Suscripcion.negocio_id, func.sum(PagoSuscripcion.monto_cents).label("cents"))
        .join(PagoSuscripcion, PagoSuscripcion.suscripcion_id == Suscripcion.id)
        .where(PagoSuscripcion.created_at >= t0, PagoSuscripcion.created_at < t1,
               PagoSuscripcion.estado == "exitoso")
        .group_by(Suscripcion.negocio_id))).all()}
    nombres = dict((await db.execute(select(Negocio.id, Negocio.nombre).where(
        Negocio.id.in_(set(consumo) | set(cobrado))))).all()) if (consumo or cobrado) else {}

    filas = []
    for nid in set(consumo) | set(cobrado):
        c = consumo.get(nid)
        usd = float(c.usd or 0) if c else 0.0
        ingreso = (cobrado.get(nid) or 0) / 100
        costo_soles = usd * tipo_cambio
        filas.append({
            "negocio_id": str(nid), "negocio": nombres.get(nid, "(eliminado)"),
            "minutos_voz": round(float(c.seg or 0) / 60, 1) if c else 0.0,
            "usos": int(c.usos) if c else 0, "tokens": int(c.tokens or 0) if c else 0,
            "costo_ia_usd": round(usd, 4), "costo_ia_soles": round(costo_soles, 2),
            "cobrado_soles": round(ingreso, 2), "margen_tras_ia_soles": round(ingreso - costo_soles, 2),
        })
    filas.sort(key=lambda f: f["costo_ia_soles"], reverse=True)
    tot = lambda k: round(sum(f[k] for f in filas), 2)  # noqa: E731
    return {"desde": desde, "hasta": hasta, "tipo_cambio": tipo_cambio, "negocios": filas,
            "totales": {k: tot(k) for k in ("minutos_voz", "costo_ia_usd", "costo_ia_soles",
                                            "cobrado_soles", "margen_tras_ia_soles")}}
