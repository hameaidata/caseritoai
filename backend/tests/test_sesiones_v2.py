"""
[v2] Tests de sesiones: caché en Redis (app/services/sesion_cache.py) y
validación por request (app/api/v1/deps.py::_sesion_vigente).

Redis se simula con fakeredis; Postgres con una sesión falsa que cuenta
cuántas consultas recibe (para verificar que el camino rápido no la toca).
"""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import fakeredis
import fakeredis.aioredis
import pytest

from app.api.v1 import deps
from app.core.config import settings
from app.services import sesion_cache


@pytest.fixture
def redis_falso(monkeypatch):
    servidor = fakeredis.FakeServer()
    cliente = fakeredis.aioredis.FakeRedis(server=servidor, decode_responses=True)
    cliente_sync = fakeredis.FakeRedis(server=servidor, decode_responses=True)
    monkeypatch.setattr(sesion_cache, "_cliente_async", lambda **k: cliente)
    monkeypatch.setattr(sesion_cache, "_cliente_sincrono", lambda: cliente_sync)
    return cliente


@pytest.fixture
def sin_redis(monkeypatch):
    monkeypatch.setattr(sesion_cache, "_cliente_async", lambda **k: None)
    monkeypatch.setattr(sesion_cache, "_cliente_sincrono", lambda: None)


class DBFalsa:
    """Imita AsyncSession.execute(...).first() para la consulta de sesiones."""

    def __init__(self, fila=None):
        self.fila = fila
        self.consultas = 0

    async def execute(self, _stmt):
        self.consultas += 1
        return SimpleNamespace(first=lambda: self.fila)


def _fila(usuario_id, expira_en=timedelta(days=7)):
    return SimpleNamespace(usuario_id=usuario_id, negocio_id=uuid4(),
                           expires_at=datetime.now(timezone.utc) + expira_en)


def run(coro):
    return asyncio.run(coro)


# ── sesion_cache ────────────────────────────────────────────────────────────

def test_registrar_y_consultar_activa(redis_falso):
    uid = uuid4()
    run(sesion_cache.registrar("h1", uid, uuid4(), datetime.now(timezone.utc) + timedelta(days=7)))
    assert run(sesion_cache.estado("h1", uid)) == sesion_cache.ACTIVA


def test_ttl_acotado_por_session_cache_ttl(redis_falso):
    run(sesion_cache.registrar("h1", uuid4(), uuid4(), datetime.now(timezone.utc) + timedelta(days=7)))
    ttl = run(redis_falso.ttl("cai:sess:h1"))
    assert 0 < ttl <= settings.SESSION_CACHE_TTL_SECONDS


def test_sesion_de_otro_usuario_no_cuenta_como_activa(redis_falso):
    run(sesion_cache.registrar("h1", uuid4(), uuid4(), None))
    assert run(sesion_cache.estado("h1", uuid4())) == sesion_cache.DESCONOCIDA


def test_revocar_deja_lapida(redis_falso):
    uid = uuid4()
    run(sesion_cache.registrar("h1", uid, uuid4(), None))
    run(sesion_cache.revocar(["h1"]))
    assert run(sesion_cache.estado("h1", uid)) == sesion_cache.REVOCADA
    assert sesion_cache.estado_sync("h1", uid) == sesion_cache.REVOCADA  # Lambda WebSocket


def test_sin_redis_devuelve_none_y_no_falla(sin_redis):
    assert run(sesion_cache.estado("h1", uuid4())) is None
    run(sesion_cache.registrar("h1", uuid4(), uuid4(), None))  # no lanza
    run(sesion_cache.revocar(["h1"]))                          # no lanza
    assert sesion_cache.estado_sync("h1", uuid4()) is None


def test_redis_caido_responde_rapido_con_none(monkeypatch):
    # Puerto cerrado: debe fallar dentro del timeout corto, no colgar el request
    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setattr(sesion_cache, "_cliente", None)
    inicio = datetime.now()
    assert run(sesion_cache.estado("h1", uuid4())) is None
    assert (datetime.now() - inicio).total_seconds() < 3


# ── deps._sesion_vigente ────────────────────────────────────────────────────

def test_camino_rapido_no_consulta_postgres(redis_falso):
    uid = uuid4()
    run(sesion_cache.registrar("h1", uid, uuid4(), None))
    db = DBFalsa()
    assert run(deps._sesion_vigente(db, "h1", str(uid))) is True
    assert db.consultas == 0


def test_revocada_en_redis_rechaza_sin_consultar_postgres(redis_falso):
    uid = uuid4()
    run(sesion_cache.revocar(["h1"]))
    db = DBFalsa(_fila(uid))  # aunque Postgres dijera activa, la lápida manda
    assert run(deps._sesion_vigente(db, "h1", str(uid))) is False
    assert db.consultas == 0


def test_cache_miss_valida_en_postgres_y_recalienta(redis_falso):
    uid = uuid4()
    db = DBFalsa(_fila(uid))
    assert run(deps._sesion_vigente(db, "h1", str(uid))) is True
    assert db.consultas == 1
    assert run(sesion_cache.estado("h1", uid)) == sesion_cache.ACTIVA
    db2 = DBFalsa()
    assert run(deps._sesion_vigente(db2, "h1", str(uid))) is True  # ya desde Redis
    assert db2.consultas == 0


def test_sesion_cerrada_en_postgres_rechaza(redis_falso):
    assert run(deps._sesion_vigente(DBFalsa(None), "h1", str(uuid4()))) is False


def test_sesion_vencida_rechaza(redis_falso):
    uid = uuid4()
    db = DBFalsa(_fila(uid, expira_en=timedelta(minutes=-1)))
    assert run(deps._sesion_vigente(db, "h1", str(uid))) is False


def test_token_de_otro_usuario_rechaza(redis_falso):
    db = DBFalsa(_fila(uuid4()))
    assert run(deps._sesion_vigente(db, "h1", str(uuid4()))) is False


def test_sin_redis_funciona_solo_con_postgres(sin_redis):
    uid = uuid4()
    assert run(deps._sesion_vigente(DBFalsa(_fila(uid)), "h1", str(uid))) is True
    assert run(deps._sesion_vigente(DBFalsa(None), "h1", str(uid))) is False


def test_dos_tokens_del_mismo_usuario_en_el_mismo_segundo_son_distintos():
    # [v2] Regresión: sin jti, un doble login en el mismo segundo daba el
    # mismo token → misma fila en sesiones_usuario → error 500.
    from app.core.security import create_access_token, decode_token
    datos = {"sub": "u1", "negocio_id": "n1"}
    t1, t2 = create_access_token(datos), create_access_token(datos)
    assert t1 != t2
    assert decode_token(t1)["sub"] == "u1" and decode_token(t1)["jti"] != decode_token(t2)["jti"]
