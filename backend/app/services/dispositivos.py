"""
[v2.1] Control de dispositivos conectados: el límite del plan contratado.

[APRENDE] Planes: 1, 3, 5 o 10 dispositivos (o el valor por defecto del sistema
durante la prueba gratuita). Reglas:

  1. QUÉ ES UN DISPOSITIVO
     - App 2.1+: el teléfono, identificado por X-Device-Id (huella del Android
       ID). Cambiar de WiFi a datos no lo convierte en otro dispositivo.
     - App anterior (sin X-Device-Id): mismo usuario + misma IP = mismo
       dispositivo. Iniciar sesión 5 veces desde el mismo teléfono ocupa 1 cupo.
       (No se agrupa por IP entre usuarios distintos: 5 celulares de 5
       empleados en el mismo WiFi comparten IP y deben contar como 5.)
  2. Solo cuentan sesiones activas y no vencidas (el token dura 7 días).
  3. Si el MISMO dispositivo vuelve a entrar, su sesión nueva reemplaza a la
     anterior: nunca ocupa un cupo extra.
  4. Si entra un dispositivo NUEVO y el plan ya está lleno, se RECHAZA (no se
     saca a nadie) y se avisa a los administradores del negocio por correo.
     Única excepción: un ADMINISTRADOR puede pedir expresamente liberar el
     dispositivo más antiguo para entrar (si no, podría quedarse sin acceso
     al panel desde donde se expulsan dispositivos).
  5. El superadmin de la plataforma no consume cupo de ningún plan.
  6. La IP se guarda solo para la regla 1 (app anterior); nunca se muestra.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone

from fastapi import Request
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.configuracion import SesionUsuario

logger = logging.getLogger(__name__)

_RE_DEVICE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
# Entre dos correos de alerta al mismo negocio (evita llenar su bandeja si un
# teléfono reintenta muchas veces).
ALERTA_CADA = timedelta(minutes=30)


class LimiteDispositivos(Exception):
    def __init__(self, maximo: int, en_uso: int, puede_liberar: bool):
        self.maximo, self.en_uso, self.puede_liberar = maximo, en_uso, puede_liberar
        texto = "1 dispositivo" if maximo == 1 else f"{maximo} dispositivos"
        self.mensaje = (
            f"Tu plan permite {texto} conectados a la vez y ya están todos en uso. "
            "Cierra sesión en otro dispositivo o pide al administrador que expulse uno "
            "desde Panel de administración → Dispositivos."
        )
        super().__init__(self.mensaje)

    def respuesta(self) -> dict:
        # "detail" es texto para que la app anterior también lo muestre bien.
        return {"detail": self.mensaje, "codigo": "LIMITE_DISPOSITIVOS",
                "max_dispositivos": self.maximo, "en_uso": self.en_uso,
                "puede_liberar": self.puede_liberar}


# ── Datos de la petición ──────────────────────────────────────────────────────

def device_id(request: Request | None) -> str | None:
    if request is None:
        return None
    v = (request.headers.get("X-Device-Id") or "").strip()
    return v if _RE_DEVICE.match(v) else None


def nombre_dispositivo(request: Request | None) -> str | None:
    if request is None:
        return None
    n = (request.headers.get("X-Device-Name") or "").strip()
    if n:
        return re.sub(r"[\x00-\x1f]", "", n)[:100]
    return (request.headers.get("User-Agent") or "desconocido")[:200]


def nombre_visible(s: SesionUsuario) -> str:
    n = (s.dispositivo or "").strip()
    if not n or n.lower().startswith(("okhttp", "dalvik", "python-", "testclient")):
        return "Celular Android (versión anterior de la app)" if s.device_id is None else "Celular"
    return n


def ip_cliente(request: Request | None) -> str | None:
    if request is None:
        return None
    viewer = (request.headers.get("CloudFront-Viewer-Address") or "").strip()
    if viewer:
        # "203.0.113.10:46532" o "[2001:db8::1]:46532"
        if viewer.startswith("["):
            return viewer[1:viewer.find("]")][:50]
        return viewer.rsplit(":", 1)[0][:50]
    xff = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    if xff:
        return xff[:50]
    return request.client.host if request.client else None


# ── Identidad del dispositivo ────────────────────────────────────────────────

def _clave(dev: str | None, ip: str | None, usuario_id) -> str:
    return f"d:{dev}" if dev else f"ip:{ip or '-'}|u:{usuario_id}"


def clave(s: SesionUsuario) -> str:
    return _clave(s.device_id, s.ip_address, s.usuario_id)


async def sesiones_vigentes(db: AsyncSession, negocio_id, apagar_vencidas: bool = False) -> list[SesionUsuario]:
    """Activas y no vencidas, de la más antigua a la más reciente.

    Solo al iniciar sesión (bajo el candado del negocio) se apagan las vencidas:
    las pantallas que LISTAN no escriben, para que varias peticiones en
    paralelo (el panel de admin pide 3 a la vez) no compitan por las mismas filas."""
    ahora = datetime.now(timezone.utc)
    if apagar_vencidas:
        await db.execute(update(SesionUsuario)
                         .where(SesionUsuario.negocio_id == negocio_id, SesionUsuario.activo == True,  # noqa: E712
                                SesionUsuario.expires_at <= ahora)
                         .values(activo=False))
    r = await db.execute(select(SesionUsuario)
                         .where(SesionUsuario.negocio_id == negocio_id, SesionUsuario.activo == True,  # noqa: E712
                                SesionUsuario.expires_at > ahora)
                         .order_by(SesionUsuario.created_at.asc()))
    return list(r.scalars().all())


def agrupar(sesiones: list[SesionUsuario]) -> dict[str, list[SesionUsuario]]:
    grupos: dict[str, list[SesionUsuario]] = {}
    for s in sesiones:
        grupos.setdefault(clave(s), []).append(s)
    return grupos


def agrupar_por_dispositivo(sesiones: list[SesionUsuario]) -> list[SesionUsuario]:
    """Una fila por dispositivo (su sesión más reciente), de la más reciente a la más antigua."""
    filas = [max(g, key=lambda s: s.created_at) for g in agrupar(sesiones).values()]
    return sorted(filas, key=lambda s: s.created_at, reverse=True)


# ── Decisión al iniciar sesión ───────────────────────────────────────────────

async def reservar_cupo(db: AsyncSession, usuario, dev: str | None, ip: str | None,
                        max_disp: int, liberar: bool = False) -> list[str]:
    """Antes de crear la sesión: aplica las reglas 2-5. Devuelve los token_hash
    cerrados (para revocarlos en Redis tras el commit) o lanza LimiteDispositivos."""
    # Un candado por negocio: dos teléfonos que entran en el mismo instante no
    # pueden ver ambos "queda 1 cupo" y pasar los dos.
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:n))"), {"n": f"disp:{usuario.negocio_id}"})
    vigentes = await sesiones_vigentes(db, usuario.negocio_id, apagar_vencidas=True)
    mia = _clave(dev, ip, usuario.id)

    # Regla 3: mismo dispositivo. Con la app nueva, además, las sesiones de la
    # app anterior de este usuario desde esta misma IP (casi seguro el mismo teléfono).
    def es_mismo(s: SesionUsuario) -> bool:
        if clave(s) == mia:
            return True
        return bool(dev) and s.device_id is None and s.usuario_id == usuario.id and s.ip_address == ip

    cerrar = [s for s in vigentes if es_mismo(s)]
    otros = agrupar([s for s in vigentes if not es_mismo(s)])

    if not getattr(usuario, "es_superadmin", False):       # regla 5
        maximo = max(int(max_disp or 1), 1)
        if len(otros) >= maximo:
            if not (liberar and usuario.es_admin):            # regla 4
                raise LimiteDispositivos(maximo, len(otros), bool(usuario.es_admin))
            antiguos = sorted(otros.values(), key=lambda g: max(x.created_at for x in g))
            while len(antiguos) >= maximo:
                cerrar.extend(antiguos.pop(0))

    for s in cerrar:
        s.activo = False
    return [s.token_hash for s in cerrar]


async def ajustar_al_limite(db: AsyncSession, negocio_id, max_disp: int, conservar_hash: str | None) -> list[str]:
    """Tras cambiar a un plan con MENOS dispositivos: deja conectados solo los
    más recientes (siempre el que hizo el cambio) y cierra el resto."""
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:n))"), {"n": f"disp:{negocio_id}"})
    grupos = list(agrupar(await sesiones_vigentes(db, negocio_id, apagar_vencidas=True)).values())
    grupos.sort(key=lambda g: (not any(s.token_hash == conservar_hash for s in g),
                               -max(s.created_at for s in g).timestamp()))
    cerrar = [s for g in grupos[max(int(max_disp or 1), 1):] for s in g]
    for s in cerrar:
        s.activo = False
    return [s.token_hash for s in cerrar]


# ── Alerta al administrador ──────────────────────────────────────────────────

async def registrar_intento_bloqueado(db: AsyncSession, usuario, nombre_equipo: str | None, error: LimiteDispositivos) -> None:
    """Guarda el intento (se ve en el panel) y avisa por correo a los
    administradores, como máximo una vez cada ALERTA_CADA. Nunca incluye la IP."""
    from app.models.configuracion import ConfiguracionNegocio
    from app.models.usuario import Usuario
    from app.services import email_service

    ahora = datetime.now(timezone.utc)
    conf = (await db.execute(select(ConfiguracionNegocio)
                             .where(ConfiguracionNegocio.negocio_id == usuario.negocio_id))).scalar_one_or_none()
    if conf is None:
        conf = ConfiguracionNegocio(negocio_id=usuario.negocio_id)
        db.add(conf)
    equipo = (nombre_equipo or "").strip()
    if not equipo or equipo.lower().startswith("okhttp"):
        equipo = "Celular Android"
    conf.intento_bloqueado_at = ahora
    conf.intento_bloqueado_detalle = f"{usuario.nombre} ({usuario.email}) · {equipo}"[:200]
    enviar = conf.alerta_dispositivos_at is None or ahora - conf.alerta_dispositivos_at >= ALERTA_CADA
    if enviar:
        conf.alerta_dispositivos_at = ahora
    await db.commit()
    if not enviar:
        return
    admins = (await db.execute(select(Usuario).where(
        Usuario.negocio_id == usuario.negocio_id, Usuario.es_admin == True, Usuario.activo == True))).scalars().all()  # noqa: E712
    for a in admins:
        try:
            await email_service.enviar_alerta_dispositivos(
                a.email, a.nombre, usuario.nombre, usuario.email, equipo, error.maximo, ahora)
        except Exception:  # el correo es un aviso: nunca debe romper el login
            logger.exception("No se pudo enviar la alerta de dispositivos a %s", a.email)
