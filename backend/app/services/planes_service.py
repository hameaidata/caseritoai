"""
[v2.1] Planes, cuenta Culqi de cobro y minutos de voz por plan.

[APRENDE] Fuente de verdad: tablas `planes` y `cuentas_culqi` (no el código).
Minutos de voz:
  - Prueba gratuita (3 días por defecto): voz ILIMITADA; los dispositivos son
    los del plan configurado en configuracion_sistema.trial_plan_id (Bodega: 1).
    Al terminar la prueba se bloquea toda la app hasta que se suscriba.
  - Plan pagado: los minutos que incluía el plan AL PAGAR, por ciclos de 30
    días contados desde fecha_inicio_plan.
  - Vencido/cancelado: 0 minutos.
  - Un negocio con clave de OpenAI PROPIA paga su consumo: no se le limita.
Los minutos usados salen de `consumo_ia` (segundos de audio realmente enviados
a OpenAI), que nunca se borra.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.configuracion import ConfiguracionNegocio, ConfiguracionSistema
from app.models.plan import ConsumoIA, CuentaCulqi, Plan
from app.models.suscripcion import EstadoSuscripcion, Suscripcion

CICLO_DIAS = 30
_PLACEHOLDER_PK = "pk_test_REEMPLAZAR"
_PLACEHOLDER_SK = "sk_test_REEMPLAZAR"


class VozAgotada(Exception):
    """Se acabaron los minutos de voz del plan. Se responde 402 con codigo VOZ_AGOTADA."""

    def __init__(self, es_admin: bool, incluidos: int, usados: float, motivo: str = "agotado"):
        self.es_admin, self.incluidos, self.usados, self.motivo = es_admin, incluidos, usados, motivo
        if motivo == "sin_plan":
            base = "Tu plan no está activo, por eso la voz está desactivada."
        elif motivo == "prueba":
            base = f"Usaste los {incluidos} minutos de voz de la prueba gratuita."
        else:
            base = f"Se agotaron los {incluidos} minutos de voz de tu plan en este periodo."
        # [v2.3] Sin invitar a pagar desde la app (política de pagos de Google Play).
        extra = (" Puedes ver el estado de tu plan en Suscripción. Mientras tanto puedes registrar a mano."
                 if es_admin else " Avisa al administrador del negocio. Mientras tanto puedes registrar a mano.")
        self.mensaje = base + extra
        super().__init__(self.mensaje)

    def respuesta(self) -> dict:
        return {"detail": self.mensaje, "codigo": "VOZ_AGOTADA", "puede_mejorar": self.es_admin,
                "minutos_incluidos": self.incluidos, "minutos_usados": round(self.usados, 1)}


# ── Lectura ──────────────────────────────────────────────────────────────────

async def config(db: AsyncSession) -> Optional[ConfiguracionSistema]:
    return (await db.execute(select(ConfiguracionSistema).where(ConfiguracionSistema.id == 1))).scalar_one_or_none()


async def planes_activos(db: AsyncSession) -> list[Plan]:
    r = await db.execute(select(Plan).where(Plan.activo == True).order_by(Plan.orden, Plan.precio_cents))  # noqa: E712
    return list(r.scalars().all())


async def plan_por_id(db: AsyncSession, plan_id) -> Optional[Plan]:
    return (await db.execute(select(Plan).where(Plan.id == plan_id))).scalar_one_or_none()


async def plan_para_dispositivos(db: AsyncSession, dispositivos: int, solo_activos: bool = True) -> Optional[Plan]:
    """Compatibilidad con la app anterior, que elegía el plan por número de dispositivos."""
    q = select(Plan).where(Plan.dispositivos == dispositivos)
    if solo_activos:
        q = q.where(Plan.activo == True)  # noqa: E712
    return (await db.execute(q.order_by(Plan.orden, Plan.precio_cents).limit(1))).scalar_one_or_none()


def claves_culqi(cuenta: Optional[CuentaCulqi]) -> tuple[str, str]:
    """(public_key, secret_key) de la cuenta del plan; si está vacía, las del .env."""
    pk = settings.CULQI_PUBLIC_KEY
    sk = settings.CULQI_SECRET_KEY
    if cuenta is not None:
        if cuenta.public_key and cuenta.public_key != _PLACEHOLDER_PK:
            pk = cuenta.public_key
        if cuenta.secret_key and cuenta.secret_key != _PLACEHOLDER_SK:
            sk = cuenta.secret_key
    return pk, sk


def enmascarar(secreto: Optional[str]) -> str:
    if not secreto:
        return ""
    return f"{secreto[:8]}…{secreto[-4:]}" if len(secreto) > 14 else "…"


# ── Minutos de voz ───────────────────────────────────────────────────────────

@dataclass
class CupoVoz:
    plan_id: Optional[object]
    plan_nombre: Optional[str]
    minutos_incluidos: int
    minutos_usados: float
    periodo_inicio: date
    periodo_fin: date
    es_trial: bool
    clave_propia: bool
    ilimitado: bool = False   # prueba gratuita vigente: voz sin límite

    @property
    def minutos_restantes(self) -> float:
        return max(0.0, self.minutos_incluidos - self.minutos_usados)

    @property
    def agotado(self) -> bool:
        return not (self.clave_propia or self.ilimitado) and self.minutos_usados >= self.minutos_incluidos

    def a_dict(self) -> dict:
        return {
            "plan_id": str(self.plan_id) if self.plan_id else None, "plan_nombre": self.plan_nombre,
            "minutos_incluidos": self.minutos_incluidos, "minutos_usados": round(self.minutos_usados, 1),
            "minutos_restantes": round(self.minutos_restantes, 1), "periodo_inicio": self.periodo_inicio,
            "periodo_fin": self.periodo_fin, "es_trial": self.es_trial, "agotado": self.agotado,
            "sin_limite": self.clave_propia or self.ilimitado, "ilimitado_prueba": self.ilimitado,
        }


def _ciclo(inicio: date, hoy: date) -> tuple[date, date]:
    k = max(0, (hoy - inicio).days // CICLO_DIAS)
    desde = inicio + timedelta(days=CICLO_DIAS * k)
    return desde, desde + timedelta(days=CICLO_DIAS)


async def minutos_usados(db: AsyncSession, negocio_id, desde: date) -> float:
    inicio = datetime.combine(desde, time.min, tzinfo=timezone.utc)
    seg = (await db.execute(select(func.coalesce(func.sum(ConsumoIA.segundos_audio), 0)).where(
        ConsumoIA.negocio_id == negocio_id, ConsumoIA.created_at >= inicio,
        ConsumoIA.clave_propia == False))).scalar_one()  # noqa: E712
    return float(seg) / 60.0


async def tiene_clave_propia(db: AsyncSession, negocio_id) -> bool:
    k = (await db.execute(select(ConfiguracionNegocio.openai_api_key)
                          .where(ConfiguracionNegocio.negocio_id == negocio_id))).scalar_one_or_none()
    return bool(k)


async def cupo_voz(db: AsyncSession, negocio_id) -> CupoVoz:
    hoy = date.today()
    sus = (await db.execute(select(Suscripcion).where(Suscripcion.negocio_id == negocio_id))).scalar_one_or_none()
    propia = await tiene_clave_propia(db, negocio_id)
    plan, incluidos, desde, hasta, es_trial, ilimitado = None, 0, hoy, hoy, False, False

    if sus is not None and sus.estado == EstadoSuscripcion.TRIAL:
        es_trial = True
        cfg = await config(db)
        plan = await plan_por_id(db, cfg.trial_plan_id) if cfg and cfg.trial_plan_id else None
        desde = sus.trial_inicio or hoy
        hasta = desde + timedelta(days=sus.trial_dias or 0)
        # [v2.2] Durante la prueba la voz tiene un tope (configuracion_sistema.trial_minutos_voz,
        # 0 = ilimitada). Al terminar la prueba se bloquea toda la app hasta suscribirse.
        tope = cfg.trial_minutos_voz if cfg and cfg.trial_minutos_voz is not None else 60
        incluidos = tope
        ilimitado = tope <= 0 and hoy < hasta
    elif sus is not None and sus.estado == EstadoSuscripcion.ACTIVA and (
            sus.fecha_vencimiento is None or sus.fecha_vencimiento >= hoy):
        plan = await plan_por_id(db, sus.plan_id) if sus.plan_id else None
        if plan is None:  # suscripción anterior a los planes en tabla
            disp = (await db.execute(select(ConfiguracionNegocio.max_dispositivos)
                                     .where(ConfiguracionNegocio.negocio_id == negocio_id))).scalar_one_or_none()
            plan = await plan_para_dispositivos(db, disp or 1, solo_activos=False)
        incluidos = sus.minutos_voz_mes if sus.minutos_voz_mes is not None else (plan.minutos_voz_mes if plan else 0)
        desde, hasta = _ciclo(sus.fecha_inicio_plan or hoy, hoy)

    usados = await minutos_usados(db, negocio_id, desde)
    return CupoVoz(plan.id if plan else None, plan.nombre if plan else None, int(incluidos), usados,
                   desde, hasta, es_trial, propia, ilimitado)


async def exigir_voz_disponible(db: AsyncSession, usuario) -> CupoVoz:
    c = await cupo_voz(db, usuario.negocio_id)
    if c.clave_propia or c.ilimitado or getattr(usuario, "es_superadmin", False):
        return c
    if c.minutos_incluidos <= 0:
        raise VozAgotada(bool(usuario.es_admin), 0, c.minutos_usados, motivo="sin_plan")
    if c.agotado:
        raise VozAgotada(bool(usuario.es_admin), c.minutos_incluidos, c.minutos_usados,
                         motivo="prueba" if c.es_trial else "agotado")
    return c


# ── [v2.2] Prueba gratuita: premio por uso ───────────────────────────────────

async def progreso_premio(db: AsyncSession, sus: Suscripcion) -> dict:
    """Cuánto le falta al negocio para ganar los días extra de prueba: cargar su
    inventario (N productos) y registrar M ventas durante la prueba."""
    from app.models.inventario import Producto
    from app.models.venta import EstadoVenta, Venta
    cfg = await config(db)
    dias = int(cfg.trial_bonus_dias) if cfg and cfg.trial_bonus_dias is not None else 7
    meta_v = int(cfg.trial_bonus_ventas) if cfg and cfg.trial_bonus_ventas is not None else 20
    meta_p = int(cfg.trial_bonus_productos) if cfg and cfg.trial_bonus_productos is not None else 10
    productos = (await db.execute(select(func.count()).select_from(Producto).where(
        Producto.negocio_id == sus.negocio_id, Producto.activo == True))).scalar_one()  # noqa: E712
    inicio = datetime.combine(sus.trial_inicio or date.today(), time.min, tzinfo=timezone.utc) - timedelta(days=1)
    ventas = (await db.execute(select(func.count()).select_from(Venta).where(
        Venta.negocio_id == sus.negocio_id, Venta.estado == EstadoVenta.ACTIVA,
        Venta.created_at >= inicio))).scalar_one()
    return {"dias": dias, "aplicado": bool(sus.trial_bonus_aplicado), "disponible": dias > 0,
            "ventas": int(ventas), "ventas_meta": meta_v, "productos": int(productos), "productos_meta": meta_p,
            "cumple": dias > 0 and ventas >= meta_v and productos >= meta_p}


async def revisar_prueba(db: AsyncSession, sus: Suscripcion | None, hoy: date | None = None) -> bool:
    """[v2.2] Llamar antes de decidir si la prueba venció. Si el negocio ya cumplió
    la meta de uso y no recibió el premio, le suma los días extra (una sola vez).
    Devuelve True si la prueba ya terminó. No hace commit."""
    if sus is None or sus.estado != EstadoSuscripcion.TRIAL:
        return False
    hoy = hoy or date.today()
    if not sus.trial_bonus_aplicado:
        p = await progreso_premio(db, sus)
        if p["cumple"]:
            sus.trial_dias = (sus.trial_dias or 0) + p["dias"]
            sus.trial_bonus_aplicado = True
            sus.recordatorio_2d_enviado = sus.recordatorio_1d_enviado = False   # avisos para el nuevo fin
    return (hoy - sus.trial_inicio).days >= (sus.trial_dias or 0)


async def max_dispositivos_trial(db: AsyncSession) -> Optional[int]:
    cfg = await config(db)
    if cfg and cfg.trial_plan_id:
        p = await plan_por_id(db, cfg.trial_plan_id)
        if p:
            return p.dispositivos
    return None
