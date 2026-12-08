"""
[v2.1] Medición de tiempos por petición (para encontrar qué hace lenta la app).

Cada petición deja UNA línea en CloudWatch:
    {"rend": 1, "m": "POST", "p": "/api/v1/clientes", "s": 201, "ms": 412,
     "db_ms": 180, "q": 6, "frio": false}
  - ms: tiempo total dentro de la Lambda
  - db_ms / q: tiempo y cantidad de consultas a Postgres (Neon)
  - frio: primera petición de un contenedor nuevo (arranque en frío)
y la respuesta lleva el header Server-Timing con los mismos datos.
`python infra/scripts/caseritoai_infra.py rendimiento` resume estas líneas.
Sin datos del negocio: solo método, ruta (con los IDs reemplazados) y tiempos.
"""
from __future__ import annotations

import contextvars
import json
import logging
import re
import time

from sqlalchemy import event

logger = logging.getLogger("caseritoai.rendimiento")

_db = contextvars.ContextVar("db_tiempos", default=None)
_frio = True
_RE_ID = re.compile(r"/[0-9a-fA-F-]{32,36}(?=/|$)|/\d+(?=/|$)")


def instrumentar_engine(engine) -> None:
    se = engine.sync_engine

    @event.listens_for(se, "before_cursor_execute")
    def _antes(conn, cursor, statement, params, context, executemany):
        conn.info.setdefault("_t0", []).append(time.perf_counter())

    @event.listens_for(se, "after_cursor_execute")
    def _despues(conn, cursor, statement, params, context, executemany):
        pila = conn.info.get("_t0")
        if not pila:
            return
        dt = time.perf_counter() - pila.pop()
        acc = _db.get()
        if acc is not None:
            acc[0] += dt
            acc[1] += 1


async def middleware(request, call_next):
    global _frio
    frio, _frio = _frio, False
    acc = [0.0, 0]
    token = _db.set(acc)
    t0 = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        total = (time.perf_counter() - t0) * 1000
        response.headers["Server-Timing"] = f"app;dur={total:.0f}, db;dur={acc[0] * 1000:.0f}"
        return response
    finally:
        total = (time.perf_counter() - t0) * 1000
        _db.reset(token)
        logger.warning(json.dumps({
            "rend": 1, "m": request.method, "p": _RE_ID.sub("/:id", request.url.path), "s": status,
            "ms": round(total), "db_ms": round(acc[0] * 1000), "q": acc[1], "frio": frio,
        }))
