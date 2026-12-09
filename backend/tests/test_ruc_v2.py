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


@pytest.mark.parametrize("numero,pais,normal,tipo", [
    ("60.803.000-K", "CL", "60803000-K", "Persona jurídica"),   # RUT del SII
    ("11.111.111-1", "cl", "11111111-1", "Persona natural"),
    ("800.197.268-4", "CO", "800197268-4", "Persona jurídica"), # NIT de la DIAN
    ("1020703023", "BO", "1020703023", "Persona jurídica"),
    ("1119380018", "BO", "1119380018", "Persona natural"),
])
def test_otros_paises_validos(numero, pais, normal, tipo):
    assert validar_id_fiscal(numero, pais) == (normal, tipo)


@pytest.mark.parametrize("numero,pais,msg", [
    ("60.803.000-1", "CL", "dígito verificador"),
    ("800.197.268-5", "CO", "dígito de verificación"),
    ("800197268", "CO", "dígito de verificación"),
    ("1020703993", "BO", "bien escrito"),
    ("123", "AR", "Perú, Chile, Bolivia y Colombia"),
])
def test_otros_paises_invalidos(numero, pais, msg):
    with pytest.raises(ValueError, match=msg):
        validar_id_fiscal(numero, pais)


async def _post_registro(c, ruc, email=None, pais=None):
    body = {"negocio": {"nombre": "Bodega X", "celular": "999"},
            "usuario": {"nombre": "Dueño", "email": email or _email(), "password": "secreta123"}}
    if ruc is not None:
        body["negocio"]["ruc"] = ruc
    if pais is not None:
        body["negocio"]["pais"] = pais
    return await c.post(f"{V}/auth/register", json=body)


def _rut_cl():
    import random
    cuerpo = str(random.randint(50_000_000, 99_999_999))
    r = 11 - sum(int(d) * (2 + i % 6) for i, d in enumerate(reversed(cuerpo))) % 11
    return f"{cuerpo}-" + {11: "0", 10: "K"}.get(r, str(r))


@requiere_bd
def test_registro_en_cada_pais_y_unico_dentro_del_pais():
    async def go():
        rut = _rut_cl()
        async with await _cliente() as c:
            cl = await _post_registro(c, rut, pais="CL")
            cl_rep = await _post_registro(c, rut.replace("-", ""), pais="CL")
            co_malo = await _post_registro(c, "800.197.268-5", pais="CO")
            ar = await _post_registro(c, "123", pais="AR")
            fila = (await _sql("select pais, ruc from negocios where id=$1", uuid.UUID(cl.json()["negocio_id"]),
                               fetch=True))[0]
            return cl, cl_rep, co_malo, ar, dict(fila), rut
    cl, cl_rep, co_malo, ar, fila, rut = asyncio.run(go())
    assert cl.status_code == 201 and fila == {"pais": "CL", "ruc": rut}
    assert cl_rep.status_code == 409 and "ese RUT" in cl_rep.json()["detail"]
    assert co_malo.status_code == 422 and ar.status_code == 422


@requiere_bd
def test_sin_pais_es_peru():
    async def go():
        ruc = _ruc()
        async with await _cliente() as c:
            r = await _post_registro(c, ruc)
        return (await _sql("select pais from negocios where id=$1", uuid.UUID(r.json()["negocio_id"]),
                           fetch=True))[0]["pais"]
    assert asyncio.run(go()) == "PE"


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
    assert asyncio.run(go()) == "UniqueViolationError"  # mismo país (PE por defecto) y mismo número


# ── [v2.1] Negocios antiguos sin RUC: la app se lo pide al administrador ──────

def test_datos_pendientes():
    from app.services.identidad_fiscal import datos_pendientes
    assert datos_pendientes(None) == ["ruc"]
    assert datos_pendientes("12345", "PE") == ["ruc"]          # RUC antiguo mal escrito
    assert datos_pendientes("20131312955", "PE") == []
    assert datos_pendientes("60803000-K", "CL") == []


@requiere_bd
def test_negocio_antiguo_completa_ruc_aunque_el_plan_este_vencido():
    async def go():
        async with await _cliente() as c:
            r = (await _post_registro(c, _ruc())).json()
            nid = uuid.UUID(r["negocio_id"])
            # Así quedaron los negocios registrados antes de v2.1: sin RUC y con plan vencido
            await _sql("update negocios set ruc=null where id=$1", nid)
            await _sql("update suscripciones set estado='VENCIDA' where negocio_id=$1", nid)
            h = {"Authorization": f"Bearer {r['access_token']}"}
            me = (await c.get(f"{V}/auth/me", headers=h)).json()
            malo = await c.patch(f"{V}/auth/completar-datos", headers=h, json={"pais": "PE", "ruc": "20131312954"})
            rut = _rut_cl()
            ok = await c.patch(f"{V}/auth/completar-datos", headers=h, json={"pais": "CL", "ruc": rut})
            otra_vez = await c.patch(f"{V}/auth/completar-datos", headers=h, json={"pais": "PE", "ruc": _ruc()})
            me2 = (await c.get(f"{V}/auth/me", headers=h)).json()
            fila = dict((await _sql("select pais, ruc from negocios where id=$1", nid, fetch=True))[0])
            return me, malo, ok, otra_vez, me2, fila, rut
    me, malo, ok, otra_vez, me2, fila, rut = asyncio.run(go())
    assert me["datos_pendientes"] == ["ruc"]
    assert malo.status_code == 422
    assert ok.status_code == 200 and ok.json()["etiqueta_id"] == "RUT" and ok.json()["datos_pendientes"] == []
    assert otra_vez.status_code == 409                          # ya completo: se cambia en Datos fiscales
    assert me2["datos_pendientes"] == [] and fila == {"pais": "CL", "ruc": rut}


@requiere_bd
def test_solo_el_admin_completa_y_el_superadmin_no_queda_frenado():
    async def go():
        async with await _cliente() as c:
            r = (await _post_registro(c, _ruc())).json()
            nid, uid = uuid.UUID(r["negocio_id"]), uuid.UUID(r["usuario_id"])
            await _sql("update negocios set ruc=null where id=$1", nid)
            h = {"Authorization": f"Bearer {r['access_token']}"}
            await _sql("update usuarios set es_admin=false where id=$1", uid)
            empleado = await c.patch(f"{V}/auth/completar-datos", headers=h, json={"pais": "PE", "ruc": _ruc()})
            await _sql("update usuarios set es_admin=true, es_superadmin=true where id=$1", uid)
            try:
                me = (await c.get(f"{V}/auth/me", headers=h)).json()
            finally:
                await _sql("update usuarios set es_superadmin=false where id=$1", uid)
            return empleado, me
    empleado, me = asyncio.run(go())
    assert empleado.status_code == 403
    assert me["datos_pendientes"] == []


@requiere_bd
def test_superadmin_corrige_el_ruc_de_cualquier_negocio():
    async def go():
        async with await _cliente() as c:
            dev = (await _post_registro(c, _ruc())).json()
            otro = (await _post_registro(c, _ruc())).json()
            ajeno_ruc = _ruc()
            tercero = (await _post_registro(c, ajeno_ruc)).json()
            nid = uuid.UUID(otro["negocio_id"])
            await _sql("update negocios set ruc='123' where id=$1", nid)   # dato antiguo mal escrito
            hd = {"Authorization": f"Bearer {dev['access_token']}"}
            ho = {"Authorization": f"Bearer {otro['access_token']}"}
            sin_permiso = await c.patch(f"{V}/suscripcion/admin/negocios/{nid}/identificacion", headers=ho,
                                        json={"pais": "PE", "ruc": _ruc()})
            await _sql("update usuarios set es_superadmin=true where id=$1", uuid.UUID(dev["usuario_id"]))
            try:
                lista = (await c.get(f"{V}/suscripcion/admin/negocios", headers=hd)).json()["negocios"]
                repetido = await c.patch(f"{V}/suscripcion/admin/negocios/{nid}/identificacion", headers=hd,
                                         json={"pais": "PE", "ruc": ajeno_ruc})
                nuevo = _ruc()
                ok = await c.patch(f"{V}/suscripcion/admin/negocios/{nid}/identificacion", headers=hd,
                                   json={"pais": "PE", "ruc": nuevo})
            finally:
                await _sql("update usuarios set es_superadmin=false where id=$1", uuid.UUID(dev["usuario_id"]))
            item = next(n for n in lista if n["negocio_id"] == otro["negocio_id"])
            return sin_permiso, item, repetido, ok, nuevo, tercero
    sin_permiso, item, repetido, ok, nuevo, _ = asyncio.run(go())
    assert sin_permiso.status_code == 403
    assert item["datos_pendientes"] == ["ruc"] and item["ruc"] == "123" and item["etiqueta_id"] == "RUC"
    assert repetido.status_code == 409
    assert ok.status_code == 200 and ok.json()["ruc"] == nuevo and ok.json()["datos_pendientes"] == []
