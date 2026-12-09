"""
[v2.1] RUC obligatorio, válido (dígito de control) y único por negocio.
"""
import asyncio
import os
import uuid

import pytest

from app.services.identidad_fiscal import validar_id_fiscal

URL = os.environ.get("TEST_DATABASE_URL")
CON_BD = bool(URL) and os.environ.get("DATABASE_URL") == URL
if CON_BD:
    from tests.test_cuenta_v2 import _sql, _cliente, _email, _ruc

requiere_bd = pytest.mark.skipif(not CON_BD, reason="requiere TEST_DATABASE_URL con PostgreSQL real")
V = "/api/v1"


@pytest.mark.parametrize("ruc,tipo", [
    ("20131312955", "Persona jurídica"),     # RUC de la SUNAT
    ("10467793549", "Persona natural"),
    ("20 1313 12955", "Persona jurídica"),   # con espacios
])
def test_ruc_valido_y_tipo(ruc, tipo):
    assert validar_id_fiscal(ruc)[1] == tipo


@pytest.mark.parametrize("ruc,msg", [
    ("20131312954", "no es válido"),         # dígito de control mal
    ("2013131295", "11 dígitos"),
    ("30131312955", "empezar con"),
    ("", "11 dígitos"),
])
def test_ruc_invalido(ruc, msg):
    with pytest.raises(ValueError, match=msg):
        validar_id_fiscal(ruc)


def test_otro_pais_aun_no_soportado():
    with pytest.raises(ValueError, match="Perú"):
        validar_id_fiscal("123", "CO")


async def _post_registro(c, ruc, email=None):
    body = {"negocio": {"nombre": "Bodega X", "celular": "999"},
            "usuario": {"nombre": "Dueño", "email": email or _email(), "password": "secreta123"}}
    if ruc is not None:
        body["negocio"]["ruc"] = ruc
    return await c.post(f"{V}/auth/register", json=body)


@requiere_bd
def test_registro_exige_ruc_valido_y_unico():
    async def go():
        ruc = _ruc("10")
        async with await _cliente() as c:
            sin = await _post_registro(c, None)
            malo = await _post_registro(c, "20131312954")
            ok = await _post_registro(c, ruc[:2] + " " + ruc[2:])          # natural, con espacio
            repetido = await _post_registro(c, ruc)
            guardado = (await _sql("select ruc from negocios where id=$1", uuid.UUID(ok.json()["negocio_id"]),
                                   fetch=True))[0]["ruc"]
            await _sql("update suscripciones set estado='ACTIVA', fecha_vencimiento=current_date+30 where negocio_id=$1",
                       uuid.UUID(ok.json()["negocio_id"]))
            fiscales = (await c.get(f"{V}/negocio/datos-fiscales",
                                    headers={"Authorization": f"Bearer {ok.json()['access_token']}"})).json()
            return sin, malo, ok, repetido, guardado, ruc, fiscales
    sin, malo, ok, repetido, guardado, ruc, fiscales = asyncio.run(go())
    assert sin.status_code == 422 and malo.status_code == 422
    assert "no es válido" in malo.text
    assert ok.status_code == 201 and guardado == ruc
    assert repetido.status_code == 409 and "Ya existe un negocio registrado con ese RUC" in repetido.json()["detail"]
    assert fiscales["ruc"] == ruc and fiscales["tipo_contribuyente"] == "Persona natural"


@requiere_bd
def test_no_se_puede_cambiar_al_ruc_de_otro_negocio_ni_quitarlo():
    async def go():
        a, b = _ruc(), _ruc()
        async with await _cliente() as c:
            ra = (await _post_registro(c, a)).json()
            await _post_registro(c, b)
            await _sql("update suscripciones set estado='ACTIVA', fecha_vencimiento=current_date+30 where negocio_id=$1",
                       uuid.UUID(ra["negocio_id"]))
            h = {"Authorization": f"Bearer {ra['access_token']}"}
            ajeno = await c.patch(f"{V}/negocio/datos-fiscales", headers=h, json={"ruc": b})
            quitar = await c.patch(f"{V}/negocio/datos-fiscales", headers=h, json={"ruc": None})
            propio = await c.patch(f"{V}/negocio/datos-fiscales", headers=h, json={"ruc": a, "direccion": "Av. 1"})
            return ajeno, quitar, propio
    ajeno, quitar, propio = asyncio.run(go())
    assert ajeno.status_code == 409
    assert quitar.status_code == 400
    assert propio.status_code == 200


@requiere_bd
def test_la_base_de_datos_impide_ruc_repetido():
    async def go():
        ruc = _ruc()
        async with await _cliente() as c:
            await _post_registro(c, ruc)
        try:
            await _sql("insert into negocios (id, nombre, celular, activo, ruc) values ($1, 'X', '9', true, $2)",
                       uuid.uuid4(), ruc)
            return "insertó"
        except Exception as e:
            return type(e).__name__
    assert asyncio.run(go()) == "UniqueViolationError"
