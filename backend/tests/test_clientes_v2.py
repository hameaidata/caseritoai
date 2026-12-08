"""
[v2.1] Guardar clientes (manual o importado de contactos) contra Postgres REAL,
y el aviso en tiempo real solo a los celulares del MISMO negocio.
"""
import asyncio
import os
import uuid

import pytest

from app.schemas.cliente import normalizar_celular

URL = os.environ.get("TEST_DATABASE_URL")
CON_BD = bool(URL) and os.environ.get("DATABASE_URL") == URL
if CON_BD:
    from tests.test_cuenta_v2 import _sql, _cliente, _registrar, _email

V = "/api/v1"
requiere_bd = pytest.mark.skipif(not CON_BD, reason="requiere TEST_DATABASE_URL con PostgreSQL real")


# ── Normalización (sin BD) ───────────────────────────────────────────────────

@pytest.mark.parametrize("entrada,esperado", [
    ("+51 987 654 321", "987654321"),
    ("0051987654321", "987654321"),
    ("987-654-321", "987654321"),
    ("(01) 234 5678", "012345678"),
    ("51 1 234 5678", "5112345678"),      # fijo de Lima con 51: no es celular, se deja
])
def test_normaliza_celulares_de_la_agenda(entrada, esperado):
    assert normalizar_celular(entrada) == esperado


@pytest.mark.parametrize("malo", ["123", "+51 987 654 321 999 888 777", ""])
def test_rechaza_numeros_imposibles_con_mensaje_claro(malo):
    with pytest.raises(ValueError):
        normalizar_celular(malo)


# ── Con BD ───────────────────────────────────────────────────────────────────

@pytest.fixture
def avisos(monkeypatch):
    enviados = []
    from app.api.v1.endpoints import clientes as mod

    async def falso(negocio_id, tipo, data=None):
        enviados.append((str(negocio_id), tipo, data))
    monkeypatch.setattr(mod, "notificar_negocio", falso)
    return enviados


async def _negocio():
    async with await _cliente() as c:
        r = await _registrar(c, _email())
    neg = uuid.UUID(r["negocio_id"])
    await _sql("update suscripciones set estado='ACTIVA', fecha_vencimiento=current_date + 30 where negocio_id=$1", neg)
    return r


def _h(r):
    return {"Authorization": f"Bearer {r['access_token']}"}


@requiere_bd
def test_importar_contacto_con_prefijo_y_sin_prefijo_es_el_mismo_cliente(avisos):
    async def go():
        r = await _negocio()
        async with await _cliente() as c:
            a = await c.post(f"{V}/clientes", headers=_h(r), json={"nombre": "  Rosa   Pérez ", "celular": "+51 987 654 321"})
            b = await c.post(f"{V}/clientes", headers=_h(r), json={"nombre": "Rosa", "celular": "987654321"})
            return r, a, b
    r, a, b = asyncio.run(go())
    assert a.status_code == 201, a.text
    assert a.json()["celular"] == "987654321" and a.json()["nombre"] == "Rosa Pérez"
    assert b.status_code == 400 and "Rosa Pérez" in b.json()["detail"]
    assert avisos == [(r["negocio_id"], "cliente_creado", {"cliente_id": a.json()["id"]})]


@requiere_bd
def test_numero_imposible_devuelve_mensaje_y_no_error_500(avisos):
    async def go():
        r = await _negocio()
        async with await _cliente() as c:
            return await c.post(f"{V}/clientes", headers=_h(r),
                                json={"nombre": "Largo", "celular": "+51 987 654 321 / 01 234 5678 anexo 12"})
    res = asyncio.run(go())
    assert res.status_code == 422
    assert "muy largo" in res.json()["detail"][0]["msg"]


@requiere_bd
def test_codigos_secuenciales_sin_repetir_aunque_se_guarden_a_la_vez(avisos):
    async def go():
        r = await _negocio()
        async with await _cliente() as c:
            res = await asyncio.gather(*[
                c.post(f"{V}/clientes", headers=_h(r), json={"nombre": f"Cliente {i}", "celular": f"9000000{i:02d}"})
                for i in range(6)])
            return r, res
    r, res = asyncio.run(go())
    assert all(x.status_code == 201 for x in res), [x.text for x in res]
    codigos = sorted(x.json()["codigo"] for x in res)
    assert codigos == [f"CLI-{i:06d}" for i in range(1, 7)]


@requiere_bd
def test_privacidad_entre_negocios(avisos):
    """El mismo celular puede ser cliente de dos bodegas; ninguna ve el de la otra
    y el aviso en tiempo real va solo al negocio que guardó."""
    async def go():
        r1, r2 = await _negocio(), await _negocio()
        async with await _cliente() as c:
            a = await c.post(f"{V}/clientes", headers=_h(r1), json={"nombre": "Juan", "celular": "955555555"})
            b = await c.post(f"{V}/clientes", headers=_h(r2), json={"nombre": "Juan B", "celular": "955555555"})
            l1 = (await c.get(f"{V}/clientes", headers=_h(r1))).json()
            l2 = (await c.get(f"{V}/clientes", headers=_h(r2))).json()
            ajeno = await c.get(f"{V}/clientes/{b.json()['id']}", headers=_h(r1))
            editar_ajeno = await c.patch(f"{V}/clientes/{b.json()['id']}", headers=_h(r1), json={"nombre": "Intruso"})
            return r1, r2, a, b, l1, l2, ajeno.status_code, editar_ajeno.status_code
    r1, r2, a, b, l1, l2, ajeno, editar = asyncio.run(go())
    assert a.status_code == 201 and b.status_code == 201, (a.text, b.text)
    assert ajeno == 404 and editar == 404, (ajeno, editar)
    assert [x["nombre"] for x in l1] == ["Juan"] and [x["nombre"] for x in l2] == ["Juan B"]
    assert ajeno == 404 and editar == 404
    assert [n for n, *_ in avisos] == [r1["negocio_id"], r2["negocio_id"]]


@requiere_bd
def test_editar_cliente_avisa_a_los_demas_celulares_del_negocio(avisos):
    async def go():
        r = await _negocio()
        async with await _cliente() as c:
            a = (await c.post(f"{V}/clientes", headers=_h(r), json={"nombre": "Ana", "celular": "911111111"})).json()
            await c.post(f"{V}/clientes", headers=_h(r), json={"nombre": "Beto", "celular": "922222222"})
            dup = await c.patch(f"{V}/clientes/{a['id']}", headers=_h(r), json={"celular": "+51 922 222 222"})
            ok = await c.patch(f"{V}/clientes/{a['id']}", headers=_h(r), json={"nombre": "Ana María"})
            return r, a, dup, ok
    r, a, dup, ok = asyncio.run(go())
    assert dup.status_code == 400 and "Beto" in dup.json()["detail"]
    assert ok.status_code == 200
    assert avisos[-1] == (r["negocio_id"], "cliente_actualizado", {"cliente_id": a["id"]})


@requiere_bd
def test_si_falla_el_aviso_en_tiempo_real_el_cliente_igual_se_guarda(monkeypatch):
    """Antes, un error de red al avisar a los celulares devolvía "Error al guardar"
    aunque el cliente SÍ quedaba guardado."""
    from app.core.config import settings
    from app.services import realtime_service as rt

    def roto(*a, **k):
        raise ConnectionError("sin red hacia API Gateway")
    monkeypatch.setattr(settings, "WS_MANAGEMENT_ENDPOINT", "https://ws.ejemplo")
    monkeypatch.setattr(rt, "_notificar_sync", roto)

    async def go():
        r = await _negocio()
        async with await _cliente() as c:
            return await c.post(f"{V}/clientes", headers=_h(r), json={"nombre": "Carla", "celular": "933333333"})
    assert asyncio.run(go()).status_code == 201


def test_aviso_en_tiempo_real_solo_a_conexiones_del_negocio(monkeypatch):
    from app.services import realtime_service as rt

    class Tabla:
        def query(self, **kw):
            # aunque el índice devolviera una fila de otro negocio, no se le envía
            return {"Items": [{"connection_id": "c1", "negocio_id": "N1"},
                              {"connection_id": "c2", "negocio_id": "N2"}]}
    enviados = []
    monkeypatch.setattr(rt, "_tabla_conexiones", lambda: Tabla())
    monkeypatch.setattr(rt, "_enviar", lambda tabla, cid, msg: enviados.append(cid))
    rt._notificar_sync("N1", b"{}")
    assert enviados == ["c1"]
