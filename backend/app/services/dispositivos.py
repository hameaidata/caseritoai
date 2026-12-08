"""
[v2.1] Control de dispositivos conectados (límite del plan).

[APRENDE] El plan que contrata el negocio limita cuántos TELÉFONOS pueden usar
la app a la vez. Reglas:

  1. Cada teléfono se identifica con X-Device-Id (Android ID con hash, que la
     app envía en cada petición). Una sesión nueva del MISMO teléfono
     reemplaza a la anterior: un celular nunca ocupa más de un cupo.
  2. Solo cuentan las sesiones activas y NO vencidas (el token dura 7 días).
  3. Si al entrar un teléfono NUEVO se supera el límite, sale el dispositivo
     que entró hace más tiempo (todas sus sesiones).
  4. Sesiones antiguas sin device_id (de versiones de la app anteriores a la
     2.1): cuando el mismo usuario entra desde un teléfono identificado, se
     cierran, porque casi siempre son del mismo celular.
  5. La IP real del teléfono viene en el header CloudFront-Viewer-Address
     (request.client.host es la IP del servidor de CloudFront, 18.68.x.x).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.configuracion import SesionUsuario

_RE_DEVICE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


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


def clave(s: SesionUsuario) -> str:
    """Un dispositivo = su device_id; una sesión sin device_id cuenta como dispositivo propio."""
    return s.device_id or f"sesion:{s.id}"


async def sesiones_vigentes(db: AsyncSession, negocio_id) -> list[SesionUsuario]:
    """Activas y no vencidas, de la más antigua a la más reciente. De paso, apaga las vencidas."""
    ahora = datetime.now(timezone.utc)
    await db.execute(update(SesionUsuario)
                     .where(SesionUsuario.negocio_id == negocio_id, SesionUsuario.activo == True,  # noqa: E712
                            SesionUsuario.expires_at <= ahora)
                     .values(activo=False))
    r = await db.execute(select(SesionUsuario)
                         .where(SesionUsuario.negocio_id == negocio_id, SesionUsuario.activo == True,  # noqa: E712
                                SesionUsuario.expires_at > ahora)
                         .order_by(SesionUsuario.created_at.asc()))
    return list(r.scalars().all())


async def liberar_cupo(db: AsyncSession, negocio_id, usuario_id, dev: str | None, max_disp: int) -> list[str]:
    """Antes de crear la sesión de `dev`: cierra lo que corresponda y devuelve los
    token_hash cerrados (para revocarlos también en Redis)."""
    vigentes = await sesiones_vigentes(db, negocio_id)
    cerrar: list[SesionUsuario] = []
    if dev:
        # Regla 1: el mismo teléfono reemplaza su sesión anterior (de cualquier usuario del negocio).
        # Regla 4: sesiones heredadas sin device_id del mismo usuario.
        cerrar = [s for s in vigentes if s.device_id == dev or (s.device_id is None and s.usuario_id == usuario_id)]
    restantes = [s for s in vigentes if s not in cerrar]
    # Regla 3: si aún no hay cupo para este teléfono, sale el dispositivo más antiguo.
    dispositivos: dict[str, list[SesionUsuario]] = {}
    for s in restantes:
        dispositivos.setdefault(clave(s), []).append(s)
    orden = sorted(dispositivos.values(), key=lambda ses: min(x.created_at for x in ses))
    while len(orden) >= max(max_disp, 1):
        cerrar.extend(orden.pop(0))
    for s in cerrar:
        s.activo = False
    return [s.token_hash for s in cerrar]


def agrupar_por_dispositivo(sesiones: list[SesionUsuario]) -> list[SesionUsuario]:
    """Una fila por dispositivo (su sesión más reciente), de la más reciente a la más antigua."""
    ultimo: dict[str, SesionUsuario] = {}
    for s in sesiones:
        k = clave(s)
        if k not in ultimo or s.created_at > ultimo[k].created_at:
            ultimo[k] = s
    return sorted(ultimo.values(), key=lambda s: s.created_at, reverse=True)
