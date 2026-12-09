"""
[v2] Tests de caché y compresión (app/main.py y suscripcion.obtener_planes).

Garantizan que: (1) ninguna respuesta privada salga cacheable, (2) /planes
sí lo sea, (3) las respuestas grandes salgan comprimidas, y (4) la compresión
funcione a través de Mangum + Function URL (el camino real en Lambda).
"""
import asyncio
import base64
import gzip
import json
from types import SimpleNamespace
import pytest

from fastapi.testclient import TestClient
from mangum import Mangum

from app.db.base import get_db
from app.main import app


class _DBSinConfig:
    async def execute(self, _stmt):
        return SimpleNamespace(scalar_one_or_none=lambda: None,
                               scalars=lambda: SimpleNamespace(all=lambda: []))


async def _db_falsa():
    yield _DBSinConfig()


def _cliente():
    app.dependency_overrides[get_db] = _db_falsa
    return TestClient(app)


@pytest.fixture(autouse=True)
def _restaurar_db_real():
    # [v2.1] La BD falsa se quita al terminar cada test: si no, los tests que
    # corren después (test_cuenta_v2, test_recuperacion_v2) heredaban la BD falsa.
    yield
    app.dependency_overrides.pop(get_db, None)


# Ruta de prueba con una respuesta grande (simula una lista de clientes)
if not any(getattr(r, "path", "") == "/_test/grande" for r in app.routes):
    app.add_api_route("/_test/grande", lambda: {"items": [{"nombre": f"Cliente {i}", "saldo": i} for i in range(300)]})


def test_respuestas_privadas_salen_no_store():
    r = _cliente().get("/health")
    assert r.headers["cache-control"] == "no-store"


def test_401_tambien_sale_no_store():
    r = _cliente().get("/api/v1/auth/me", headers={"Authorization": "Bearer x.y.z"})
    assert r.status_code == 401
    assert r.headers["cache-control"] == "no-store"


def test_planes_es_cacheable_5_minutos():
    r = _cliente().get("/api/v1/suscripcion/planes")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "public, max-age=300, s-maxage=300"
    # [v2.1] Los planes salen de la tabla `planes` (esta BD falsa no tiene ninguno)
    assert r.json()["planes"] == []


def test_respuesta_grande_sale_comprimida():
    r = _cliente().get("/_test/grande", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
    assert len(r.json()["items"]) == 300  # TestClient descomprime solo


def test_respuesta_chica_no_se_comprime():
    r = _cliente().get("/health", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in r.headers


def test_gzip_atraviesa_mangum_como_en_lambda():
    # Evento con la forma que envía una Lambda Function URL (payload v2.0)
    evento = {"version": "2.0", "routeKey": "$default", "rawPath": "/_test/grande", "rawQueryString": "",
              "headers": {"host": "x.lambda-url.us-east-1.on.aws", "accept-encoding": "gzip"},
              "requestContext": {"http": {"method": "GET", "path": "/_test/grande", "sourceIp": "1.1.1.1",
                                          "protocol": "HTTP/1.1", "userAgent": "t"},
                                 "stage": "$default", "requestId": "r", "routeKey": "$default", "accountId": "1",
                                 "apiId": "a", "domainName": "x", "domainPrefix": "x", "time": "t", "timeEpoch": 0},
              "isBase64Encoded": False}
    app.dependency_overrides[get_db] = _db_falsa
    # [v2.1] Mangum usa el event loop "actual" (como en Lambda). Si antes corrió un
    # test con asyncio.run(), no queda loop actual: se crea uno nuevo.
    asyncio.set_event_loop(asyncio.new_event_loop())
    res = Mangum(app, lifespan="off")(evento, None)
    assert res["statusCode"] == 200
    assert res["headers"]["content-encoding"] == "gzip"
    assert res["isBase64Encoded"] is True
    cuerpo = json.loads(gzip.decompress(base64.b64decode(res["body"])))
    assert len(cuerpo["items"]) == 300
    original = len(json.dumps(cuerpo).encode())
    comprimido = len(base64.b64decode(res["body"]))
    print(f"\n  JSON de 300 clientes: {original} B → {comprimido} B gzip ({100 - comprimido * 100 // original}% menos)")


# ── [v2] Páginas públicas de Google Play ─────────────────────────────────────

def test_paginas_publicas_de_play_responden_y_son_cacheables():
    c = _cliente()
    for ruta, texto in (("/privacidad", "Política de privacidad"), ("/eliminar-cuenta", "Eliminar tu cuenta")):
        r = c.get(ruta)
        assert r.status_code == 200 and "text/html" in r.headers["content-type"]
        assert texto in r.text
        assert r.headers["cache-control"].startswith("public")
    pol = c.get("/privacidad").text
    for obligatorio in ("OpenAI", "Culqi", "30 días", "/eliminar-cuenta", "No guardamos las grabaciones"):
        assert obligatorio in pol, obligatorio
    elim = c.get("/eliminar-cuenta").text
    assert "/api/v1/cuenta/eliminar-web" in elim and "/api/v1/cuenta/cancelar-eliminacion" in elim
