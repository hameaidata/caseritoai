"""
[v2.1] Control de dispositivos (límite del plan contratado) contra Postgres REAL.

Reglas (app/services/dispositivos.py):
- Un dispositivo = el teléfono (X-Device-Id); con la app anterior, mismo usuario + misma IP.
- El mismo dispositivo que entra N veces ocupa 1 cupo.
- Plan lleno + dispositivo nuevo → se RECHAZA (409), no se saca a nadie, y se
  avisa a los administradores por correo (máx. 1 cada 30 min). Sin IP en ningún lado.
- Solo un administrador puede pedir liberar el dispositivo más antiguo para entrar.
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
    from tests.test_culqi_v2 import culqi, _negocio_con_clave  # noqa: F401  (fixture)

V = "/api/v1"
IP_CASA = "190.237.10.20:51515"


def _h(token=None, dev=None, nombre=None, ip=IP_CASA):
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


def _tel(n):
    return f"dev-{n:016d}"


async def _post_login(c, email, dev=None, liberar=False, **kw):
    body = {"email": email, "password": "secreta123"}
    if liberar:
        body["liberar_dispositivo"] = True
    return await c.post(f"{V}/auth/login", json=body, headers=_h(dev=dev, **kw))


async def _login(c, email, dev=None, **kw):
    r = await _post_login(c, email, dev, **kw)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


async def _negocio(max_disp):
    async with await _cliente() as c:
        email = _email()
        r = await _registrar(c, email)
    neg = uuid.UUID(r["negocio_id"])
    await _sql("update configuracion_negocio set max_dispositivos=$2 where negocio_id=$1", neg, max_disp)
    await _sql("update sesiones_usuario set activo=false where negocio_id=$1", neg)  # parte limpio
    # plan pagado vigente: otras pruebas de la suite pueden dejar la prueba gratuita en 0 días
    await _sql("update suscripciones set estado='ACTIVA', fecha_vencimiento=current_date + 30 where negocio_id=$1", neg)
    return neg, email


async def _empleado(c, token_admin, dev_admin):
    e = _email()
    r = await c.post(f"{V}/admin/usuarios", headers=_h(token_admin, dev_admin),
                     json={"nombre": "Empleado", "email": e, "password": "secreta123"})
    assert r.status_code in (200, 201), r.text
    return e


async def _lista(c, token, dev=None):
    r = await c.get(f"{V}/admin/sesiones", headers=_h(token, dev))
    assert r.status_code == 200, r.text
    return r.json()


async def _vivo(c, token, dev=None):
    return (await c.get(f"{V}/auth/me", headers=_h(token, dev))).status_code == 200


@pytest.fixture
def correos(monkeypatch):
    enviados = []
    from app.services import email_service

    async def falso(to_email, *a, **kw):
        enviados.append((to_email, a))
    monkeypatch.setattr(email_service, "enviar_alerta_dispositivos", falso)
    return enviados


# ── Mismo dispositivo = 1 cupo ───────────────────────────────────────────────

def test_mismo_telefono_que_entra_cinco_veces_ocupa_un_solo_cupo(correos):
    async def go():
        neg, email = await _negocio(2)
        async with await _cliente() as c:
            tokens = [await _login(c, email, _tel(1), nombre="Samsung SM-A155M") for _ in range(5)]
            otro = await _login(c, email, _tel(2))                 # hay cupo para un 2º teléfono
            lista = await _lista(c, tokens[-1], _tel(1))
            return lista, [await _vivo(c, t) for t in tokens], await _vivo(c, otro)
    lista, vivos, otro = asyncio.run(go())
    assert len(lista) == 2 and otro
    assert vivos == [False, False, False, False, True], "cada reingreso reemplaza la sesión anterior"
    yo = [x for x in lista if x["es_yo"]]
    assert len(yo) == 1 and yo[0]["dispositivo"] == "Samsung SM-A155M"
    assert not correos


def test_app_anterior_mismo_usuario_misma_ip_es_un_dispositivo(correos):
    """El caso de la captura: la app sin X-Device-Id, mismo usuario, misma IP."""
    async def go():
        neg, email = await _negocio(2)
        async with await _cliente() as c:
            for _ in range(4):
                t = await _login(c, email)
            otra_ip = await _login(c, email, ip="181.65.1.2:4000")   # otra red = otro dispositivo
            tercero = await _post_login(c, email, ip="200.48.9.9:4000")
            return await _lista(c, t), otra_ip, tercero.status_code
    lista, _, tercero = asyncio.run(go())
    assert len(lista) == 2
    assert tercero == 409
    assert all(x["ip_address"] is None for x in lista), "la IP nunca se muestra"
    assert all("anterior" in x["dispositivo"] for x in lista)


def test_usuarios_distintos_en_el_mismo_wifi_son_dispositivos_distintos(correos):
    async def go():
        neg, email = await _negocio(1)
        async with await _cliente() as c:
            await _sql("update configuracion_negocio set max_dispositivos=2 where negocio_id=$1", neg)
            t = await _login(c, email)
            emp = await _empleado(c, t, None)
            await _sql("update configuracion_negocio set max_dispositivos=1 where negocio_id=$1", neg)
            await _sql("update sesiones_usuario set activo=false where negocio_id=$1", neg)
            await _login(c, email)
            r = await _post_login(c, emp)                         # misma IP, otro usuario
            return r.status_code
    assert asyncio.run(go()) == 409, "misma IP no debe permitir colar más celulares que el plan"


# ── Plan lleno: se rechaza, no se expulsa ────────────────────────────────────

def test_plan_de_cinco_lleno_rechaza_al_sexto_y_libera_cuando_uno_sale(correos):
    async def go():
        neg, email = await _negocio(5)
        async with await _cliente() as c:
            t = {n: await _login(c, email, _tel(n)) for n in range(1, 6)}
            r6 = await _post_login(c, email, _tel(6))                 # 6º: rechazado
            vivos_tras_rechazo = [await _vivo(c, t[n]) for n in t]
            assert (await c.post(f"{V}/auth/logout", headers=_h(t[5], _tel(5)))).status_code == 204
            t6 = await _login(c, email, _tel(6))                      # ahora sí entra
            r7 = await _post_login(c, email, _tel(7))                 # y el 7º no
            return r6, vivos_tras_rechazo, await _vivo(c, t6), r7.status_code
    r6, vivos, seis, r7 = asyncio.run(go())
    assert r6.status_code == 409
    cuerpo = r6.json()
    assert cuerpo["codigo"] == "LIMITE_DISPOSITIVOS" and cuerpo["max_dispositivos"] == 5 and cuerpo["en_uso"] == 5
    assert "5 dispositivos" in cuerpo["detail"] and isinstance(cuerpo["detail"], str)
    assert all(vivos), "rechazar al 6º no saca a ninguno de los 5"
    assert seis and r7 == 409


def test_plan_de_un_dispositivo(correos):
    async def go():
        neg, email = await _negocio(1)
        async with await _cliente() as c:
            await _login(c, email, _tel(1))
            await _login(c, email, _tel(1))                           # mismo teléfono: ok
            return (await _post_login(c, email, _tel(2))).json()
    r = asyncio.run(go())
    assert r["codigo"] == "LIMITE_DISPOSITIVOS" and "1 dispositivo " in r["detail"]


def test_alerta_al_administrador_una_vez_y_sin_ip(correos):
    async def go():
        neg, email = await _negocio(1)
        async with await _cliente() as c:
            t1 = await _login(c, email, _tel(1))
            for _ in range(3):
                await _post_login(c, email, _tel(2), nombre="Xiaomi Redmi 13C", ip="45.5.5.5:1")
            res = (await c.get(f"{V}/admin/dispositivos/resumen", headers=_h(t1, _tel(1)))).json()
            return res, email
    res, email = asyncio.run(go())
    assert len(correos) == 1 and correos[0][0] == email, "1 correo a los admins, no uno por intento"
    texto = repr(correos[0])
    assert "45.5.5.5" not in texto and "Xiaomi Redmi 13C" in texto
    assert res["max_dispositivos"] == 1 and res["en_uso"] == 1
    assert "Xiaomi Redmi 13C" in res["ultimo_intento_bloqueado"]["detalle"]
    assert "45.5.5.5" not in repr(res)


def test_solo_el_administrador_puede_liberar_el_mas_antiguo(correos):
    async def go():
        neg, email = await _negocio(2)
        async with await _cliente() as c:
            await _sql("update configuracion_negocio set max_dispositivos=3 where negocio_id=$1", neg)
            ta = await _login(c, email, _tel(1))
            emp = await _empleado(c, ta, _tel(1))
            await _sql("update configuracion_negocio set max_dispositivos=2 where negocio_id=$1", neg)
            tb = await _login(c, emp, _tel(2))
            r_emp = await _post_login(c, emp, _tel(3), liberar=True)   # empleado: no puede
            r_adm = await _post_login(c, email, _tel(4))
            r_lib = await _post_login(c, email, _tel(4), liberar=True) # admin: sí
            return (r_emp.status_code, r_emp.json().get("puede_liberar"), r_adm.json()["puede_liberar"],
                    r_lib.status_code, await _vivo(c, ta), await _vivo(c, tb))
    st_emp, puede_emp, puede_adm, st_lib, a, b = asyncio.run(go())
    assert st_emp == 409 and puede_emp is False
    assert puede_adm is True and st_lib == 200
    assert not a and b, "sale el dispositivo conectado hace más tiempo"


# ── Otras reglas ─────────────────────────────────────────────────────────────

def test_sesiones_vencidas_no_ocupan_cupo(correos):
    async def go():
        neg, email = await _negocio(1)
        async with await _cliente() as c:
            await _login(c, email, _tel(1))
            await _sql("update sesiones_usuario set expires_at=now()-interval '1 minute' where negocio_id=$1", neg)
            return (await _post_login(c, email, _tel(2))).status_code
    assert asyncio.run(go()) == 200


def test_app_nueva_cierra_sesiones_viejas_del_mismo_telefono(correos):
    async def go():
        neg, email = await _negocio(5)
        async with await _cliente() as c:
            viejas = [await _login(c, email) for _ in range(2)]
            t = await _login(c, email, _tel(1))                       # misma IP, ya con la app nueva
            return [await _vivo(c, v) for v in viejas], await _lista(c, t, _tel(1))
    viejas, lista = asyncio.run(go())
    assert viejas == [False, False] and len(lista) == 1


def test_expulsar_un_telefono_cierra_todas_sus_sesiones_y_libera_el_cupo(correos):
    async def go():
        neg, email = await _negocio(2)
        async with await _cliente() as c:
            ta = await _login(c, email, _tel(1))
            tb = await _login(c, email, _tel(2))
            fila_b = [x for x in await _lista(c, ta, _tel(1)) if not x["es_yo"]][0]
            r = await c.delete(f"{V}/admin/sesiones/{fila_b['sesion_id']}", headers=_h(ta, _tel(1)))
            tc = await _post_login(c, email, _tel(3))
            return r.status_code, await _vivo(c, tb), tc.status_code
    st, b, c3 = asyncio.run(go())
    assert st == 204 and not b and c3 == 200


def test_el_administrador_del_negocio_no_puede_subirse_el_limite(correos):
    async def go():
        neg, email = await _negocio(1)
        async with await _cliente() as c:
            t = await _login(c, email, _tel(1))
            r = await c.patch(f"{V}/negocio/configuracion", json={"max_dispositivos": 50}, headers=_h(t, _tel(1)))
            m = (await _sql("select max_dispositivos m from configuracion_negocio where negocio_id=$1", neg, fetch=True))[0]["m"]
            return r.status_code, m
    st, m = asyncio.run(go())
    assert st == 403 and m == 1


def test_bajar_a_un_plan_menor_deja_conectado_al_que_paga(culqi, correos):
    async def go():
        await _negocio_con_clave()                                    # clave Culqi de pruebas
        neg, email = await _negocio(3)
        async with await _cliente() as c:
            t = [await _login(c, email, _tel(n)) for n in (1, 2, 3)]
            culqi([(201, {"id": "chr_disp_1", "state": "Exitosa"})])
            r = await c.post(f"{V}/suscripcion/pagar", headers=_h(t[0], _tel(1)),
                             json={"culqi_token": "tkn_test_abc", "num_dispositivos": 1})
            assert r.status_code == 200, r.text
            return [await _vivo(c, x) for x in t]
    assert asyncio.run(go()) == [True, False, False]
