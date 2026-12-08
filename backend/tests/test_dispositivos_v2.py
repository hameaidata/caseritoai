"""
[v2.1] Control de dispositivos (límite del plan) contra un Postgres REAL.

El caso reportado: un solo teléfono aparecía 3 veces en "Dispositivos
conectados" (cada inicio de sesión sumaba una sesión) y las 3 decían
"(este dispositivo)".
"""
import asyncio
import os
import uuid

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL or os.environ.get("DATABASE_URL") != URL,
                                reason="requiere TEST_DATABASE_URL (y DATABASE_URL igual) con PostgreSQL real")

if URL and os.environ.get("DATABASE_URL") == URL:
    from tests.test_cuenta_v2 import _sql, _cliente, _registrar, _email

V = "/api/v1"
TEL_A, TEL_B, TEL_C = "dev-aaaaaaaaaaaaaaaa", "dev-bbbbbbbbbbbbbbbb", "dev-cccccccccccccccc"


def _h(token=None, dev=None, nombre=None, ip=None):
    h = {}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if dev:
        h["X-Device-Id"] = dev
    if nombre:
        h["X-Device-Name"] = nombre
    if ip:
        h["CloudFront-Viewer-Address"] = ip
    return h


async def _login(c, email, dev=None, **kw):
    r = await c.post(f"{V}/auth/login", json={"email": email, "password": "secreta123"}, headers=_h(dev=dev, **kw))
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


async def _negocio(max_disp=2):
    async with await _cliente() as c:
        email = _email()
        r = await _registrar(c, email)
    neg = uuid.UUID(r["negocio_id"])
    await _sql("update configuracion_negocio set max_dispositivos=$2 where negocio_id=$1", neg, max_disp)
    await _sql("update sesiones_usuario set activo=false where negocio_id=$1", neg)  # parte limpio
    # plan pagado vigente: otras pruebas de la suite pueden dejar la prueba gratuita en 0 días
    await _sql("update suscripciones set estado='ACTIVA', fecha_vencimiento=current_date + 30 where negocio_id=$1", neg)
    return neg, email


async def _lista(c, token, dev=None):
    r = await c.get(f"{V}/admin/sesiones", headers=_h(token, dev))
    assert r.status_code == 200, r.text
    return r.json()


async def _vivo(c, token, dev=None):
    return (await c.get(f"{V}/auth/me", headers=_h(token, dev))).status_code == 200


def test_mismo_telefono_que_entra_tres_veces_ocupa_un_solo_cupo():
    async def go():
        neg, email = await _negocio(max_disp=3)
        async with await _cliente() as c:
            t1 = await _login(c, email, TEL_A, nombre="Samsung SM-A155M", ip="190.237.10.20:51515")
            t2 = await _login(c, email, TEL_A, nombre="Samsung SM-A155M", ip="190.237.10.20:51600")
            t3 = await _login(c, email, TEL_A, nombre="Samsung SM-A155M", ip="190.237.10.21:40000")
            lista = await _lista(c, t3, TEL_A)
            return lista, await _vivo(c, t1), await _vivo(c, t3)
    lista, vivo1, vivo3 = asyncio.run(go())
    assert len(lista) == 1, lista
    assert lista[0]["es_yo"] is True and lista[0]["dispositivo"] == "Samsung SM-A155M"
    assert lista[0]["ip_address"] == "190.237.10.21", "IP real del teléfono, no la de CloudFront"
    assert vivo3 and not vivo1, "la sesión anterior del mismo teléfono queda reemplazada"


def test_telefono_nuevo_sobre_el_limite_saca_al_mas_antiguo_y_no_a_un_reingreso():
    async def go():
        neg, email = await _negocio(max_disp=2)
        async with await _cliente() as c:
            ta = await _login(c, email, TEL_A)
            tb = await _login(c, email, TEL_B)
            tb2 = await _login(c, email, TEL_B)          # B vuelve a entrar: NO debe sacar a A
            sigue_a = await _vivo(c, ta)
            tc = await _login(c, email, TEL_C)           # C es nuevo: sale A (el más antiguo)
            return sigue_a, await _vivo(c, ta), await _vivo(c, tb2), await _vivo(c, tc), await _lista(c, tc, TEL_C)
    sigue_a, a, b, cc, lista = asyncio.run(go())
    assert sigue_a, "el reingreso del mismo teléfono no consume cupo"
    assert not a and b and cc
    assert len(lista) == 2


def test_este_dispositivo_solo_marca_la_sesion_actual():
    async def go():
        neg, email = await _negocio(max_disp=3)
        async with await _cliente() as c:
            await _login(c, email, TEL_A)
            tb = await _login(c, email, TEL_B)           # mismo usuario, otro teléfono
            return await _lista(c, tb, TEL_B)
    lista = asyncio.run(go())
    assert len(lista) == 2
    assert [x["es_yo"] for x in lista].count(True) == 1


def test_sesiones_vencidas_no_cuentan_ni_se_listan():
    async def go():
        neg, email = await _negocio(max_disp=2)
        async with await _cliente() as c:
            ta = await _login(c, email, TEL_A)
            await _sql("update sesiones_usuario set expires_at=now()-interval '1 day' where negocio_id=$1", neg)
            tb = await _login(c, email, TEL_B)
            tc = await _login(c, email, TEL_C)
            return await _lista(c, tc, TEL_C), await _vivo(c, tb), ta
    lista, b, _ = asyncio.run(go())
    assert len(lista) == 2 and b, "la vencida no ocupaba cupo: B y C conviven"


def test_sesiones_antiguas_sin_identificador_del_mismo_usuario_se_cierran():
    """Las 3 sesiones del reporte (app anterior, sin X-Device-Id) se limpian solas
    al entrar con la app nueva; las de OTRO usuario del negocio no se tocan."""
    async def go():
        neg, email = await _negocio(max_disp=5)
        async with await _cliente() as c:
            viejas = [await _login(c, email) for _ in range(3)]       # sin device id
            await _sql("update usuarios set es_admin=true where negocio_id=$1", neg)
            r = await c.post(f"{V}/admin/usuarios", headers=_h(viejas[-1]),
                             json={"nombre": "Empleado", "email": (e2 := _email()), "password": "secreta123"})
            assert r.status_code in (200, 201), r.text
            t_emp = await _login(c, e2)                                # empleado, app vieja
            nueva = await _login(c, email, TEL_A)                      # dueño con app nueva
            return ([await _vivo(c, t) for t in viejas], await _vivo(c, t_emp),
                    await _lista(c, nueva, TEL_A))
    viejas, empleado, lista = asyncio.run(go())
    assert viejas == [False, False, False]
    assert empleado, "la sesión del empleado (otro usuario) se mantiene"
    assert len(lista) == 2


def test_expulsar_un_telefono_cierra_todas_sus_sesiones():
    async def go():
        neg, email = await _negocio(max_disp=3)
        async with await _cliente() as c:
            ta = await _login(c, email, TEL_A)
            tb = await _login(c, email, TEL_B)
            fila_b = [x for x in await _lista(c, ta, TEL_A) if not x["es_yo"]][0]
            r = await c.delete(f"{V}/admin/sesiones/{fila_b['sesion_id']}", headers=_h(ta, TEL_A))
            return r.status_code, await _vivo(c, tb), await _vivo(c, ta)
    st, b, a = asyncio.run(go())
    assert st == 204 and not b and a
