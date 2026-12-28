"""[v2.2] Tiempo de uso de la app, para las estadísticas del superadmin.

Con cada petición autenticada se anota la actividad del usuario, como máximo una
escritura por minuto por usuario y por instancia de Lambda. Si entre dos marcas
pasaron 5 minutos o menos, ese lapso cuenta como uso; si pasó más, se cuenta 1
minuto (abrió la app de nuevo). Es una estimación: no mide la pantalla encendida.
Nunca debe frenar ni romper la petición del usuario.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text

logger = logging.getLogger(__name__)
_TZ = ZoneInfo("America/Lima")
_ultima: dict[str, float] = {}
_INTERVALO_S = 60

_SQL = text("""
insert into actividad_diaria (usuario_id, fecha, negocio_id, minutos, peticiones, ultimo_ts)
values (:u, :f, :n, 1, 1, now())
on conflict (usuario_id, fecha) do update set
  minutos = actividad_diaria.minutos + case
      when now() - actividad_diaria.ultimo_ts <= interval '5 minutes'
        then greatest(1, round(extract(epoch from now() - actividad_diaria.ultimo_ts) / 60))::int
      else 1 end,
  peticiones = actividad_diaria.peticiones + 1,
  ultimo_ts = now()
""")


async def anotar(usuario_id, negocio_id) -> None:
    clave = str(usuario_id)
    ahora = time.monotonic()
    if ahora - _ultima.get(clave, 0) < _INTERVALO_S:
        return
    _ultima[clave] = ahora
    if len(_ultima) > 20000:
        _ultima.clear()
    try:
        from app.db.base import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            await db.execute(_SQL, {"u": usuario_id, "n": negocio_id, "f": datetime.now(_TZ).date()})
            await db.commit()
    except Exception:  # la estadística nunca rompe la app
        logger.error("No se pudo anotar la actividad (usuario=%s)", usuario_id, exc_info=True)
