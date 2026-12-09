"""
[v2.1] Cobro de suscripción con Culqi, incluido 3D Secure, contra un Postgres REAL.

Culqi se SIMULA (no se llama a api.culqi.com): un transporte falso de httpx
responde como Culqi y guarda cada cargo que recibe, para comprobar qué envía
el backend. Los códigos son los de Culqi:
  201 = cobrado · 200 = el banco exige 3DS (aún NO se cobró) · 4xx = rechazado
"""
import asyncio
import os
import uuid
from datetime import date, timedelta

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL or os.environ.get("DATABASE_URL") != URL,
                                reason="requiere TEST_DATABASE_URL (y DATABASE_URL igual) con PostgreSQL real")

if URL and os.environ.get("DATABASE_URL") == URL:
    import httpx
    from app.api.v1.endpoints import suscripcion as mod
    from tests.test_cuenta_v2 import _sql, _cliente, _registrar, _email

AUTH3DS = {"eci": "05", "xid": "Nmp3VFdWMlEwZ1VEQmNqd2U=", "cavv": "AAACAgSRBklmQCFgMpEGAAAAAAA=",
           "protocolVersion": "2.1.0", "directoryServerTransactionId": "88debec7-a798-46d1-bcfb-db3075fedb82"}


class CulqiFalso:
    """Responde en orden la lista de (status, json) y anota los cargos recibidos."""

    def __init__(self, respuestas):
        self.respuestas, self.cargos = list(respuestas), []

    def transporte(self):
        def handler(request):
            import json
            self.cargos.append({"auth": request.headers.get("authorization"), **json.loads(request.content)})
            status, cuerpo = self.respuestas.pop(0)
            return httpx.Response(status, json=cuerpo)
        return httpx.MockTransport(handler)


@pytest.fixture
def culqi(monkeypatch):
    holder = {}
    real = httpx.AsyncClient

    def fabrica(respuestas):
        f = CulqiFalso(respuestas)
        # Solo los clientes SIN transporte propio (el del cobro) van al Culqi falso;
        # el cliente de pruebas que habla con la app (ASGITransport) queda igual.
        monkeypatch.setattr(mod.httpx, "AsyncClient",
                            lambda **kw: real(**kw) if "transport" in kw else real(transport=f.transporte(), **kw))
        holder["f"] = f
        return f
    return fabrica


async def _negocio_con_clave():
    if not await _sql("select 1 from configuracion_sistema where id=1", fetch=True):
        cols = await _sql("""select column_name, data_type from information_schema.columns
                             where table_name='configuracion_sistema' and is_nullable='NO'
                               and column_default is null and column_name <> 'id'""", fetch=True)
        vals = {c["column_name"]: ("" if "char" in c["data_type"] or c["data_type"] == "text" else 0) for c in cols}
        ks = ["id", *vals]
        await _sql(f"insert into configuracion_sistema ({','.join(ks)}) values ({','.join('$%d' % (i + 1) for i in range(len(ks)))})",
                   1, *vals.values())
    await _sql("update configuracion_sistema set culqi_secret_key='sk_test_SIMULADA', plan_1_dispositivo_cents=3990 where id=1")
    # [v2.1] El cobro usa la cuenta Culqi del plan (tablas cuentas_culqi y planes)
    await _sql("update cuentas_culqi set secret_key='sk_test_SIMULADA', public_key='pk_test_SIMULADA'")
    await _sql("update planes set precio_automatico=false, precio_cents=3990, activo=true where codigo='bodega-1'")
    async with await _cliente() as c:
        r = await _registrar(c, _email())
    return r


async def _pagar(r, **extra):
    async with await _cliente() as c:
        return await c.post("/api/v1/suscripcion/pagar", headers={"Authorization": f"Bearer {r['access_token']}"},
                            json={"culqi_token": "tkn_test_abc", "num_dispositivos": 1, **extra})


async def _estado(negocio_id):
    s = (await _sql("select estado::text, fecha_vencimiento from suscripciones where negocio_id=$1",
                    uuid.UUID(negocio_id), fetch=True))[0]
    pagos = (await _sql("select count(*) n from pagos_suscripcion p join suscripciones s on s.id=p.suscripcion_id "
                        "where s.negocio_id=$1", uuid.UUID(negocio_id), fetch=True))[0]["n"]
    return s["estado"], s["fecha_vencimiento"], pagos


def test_cobro_directo_activa_el_plan_con_monto_del_servidor(culqi):
    async def go():
        r = await _negocio_con_clave()
        f = culqi([(201, {"id": "chr_test_1", "state": "Exitosa"})])
        res = await _pagar(r, device_finger_print_id="dev-123")
        assert res.status_code == 200 and res.json()["requiere_3ds"] is False, res.text
        cargo = f.cargos[0]
        assert cargo["amount"] == 3990 and cargo["currency_code"] == "PEN"       # monto calculado en el servidor
        assert cargo["auth"] == "Bearer sk_test_SIMULADA"                         # clave secreta solo en el backend
        assert cargo["antifraud_details"]["device_finger_print_id"] == "dev-123"
        assert "authentication_3DS" not in cargo
        estado, vence, pagos = await _estado(r["negocio_id"])
        assert estado == "ACTIVA" and vence == date.today() + timedelta(days=30) and pagos == 1
    asyncio.run(go())


def test_3ds_primero_pide_validacion_y_luego_cobra(culqi):
    async def go():
        r = await _negocio_con_clave()
        f = culqi([(200, {"action_code": "REVIEW", "user_message": "Autenticar"}),
                   (201, {"id": "chr_test_3ds", "state": "Exitosa"})])
        # 1er intento: Culqi pide 3DS → la app debe validar, NADA se activa ni se cobra
        res1 = await _pagar(r, device_finger_print_id="dev-xyz")
        assert res1.status_code == 200 and res1.json()["requiere_3ds"] is True, res1.text
        assert await _estado(r["negocio_id"]) == ("TRIAL", (await _estado(r["negocio_id"]))[1], 0)
        # 2do intento: mismo token y misma huella + authentication_3DS
        res2 = await _pagar(r, device_finger_print_id="dev-xyz", authentication_3DS=AUTH3DS)
        assert res2.status_code == 200 and res2.json()["requiere_3ds"] is False, res2.text
        segundo = f.cargos[1]
        assert segundo["authentication_3DS"] == AUTH3DS
        assert segundo["source_id"] == f.cargos[0]["source_id"] == "tkn_test_abc"
        assert segundo["antifraud_details"]["device_finger_print_id"] == "dev-xyz"
        estado, _, pagos = await _estado(r["negocio_id"])
        assert estado == "ACTIVA" and pagos == 1
    asyncio.run(go())


def test_rechazo_del_banco_no_activa_y_muestra_mensaje_de_culqi(culqi):
    async def go():
        r = await _negocio_con_clave()
        culqi([(402, {"user_message": "Tu tarjeta no tiene fondos suficientes."})])
        res = await _pagar(r)
        assert res.status_code == 402 and "fondos" in res.json()["detail"]
        estado, _, pagos = await _estado(r["negocio_id"])
        assert estado == "TRIAL" and pagos == 0
    asyncio.run(go())


def test_renovacion_anticipada_no_pierde_dias(culqi):
    async def go():
        r = await _negocio_con_clave()
        vence_actual = date.today() + timedelta(days=10)
        await _sql("update suscripciones set estado='ACTIVA', fecha_vencimiento=$2 where negocio_id=$1",
                   uuid.UUID(r["negocio_id"]), vence_actual)
        culqi([(201, {"id": "chr_test_ren", "state": "Exitosa"})])
        assert (await _pagar(r)).status_code == 200
        _, vence, _ = await _estado(r["negocio_id"])
        assert vence == vence_actual + timedelta(days=30), "debe sumar 30 días al vencimiento vigente"
    asyncio.run(go())


def test_auth3ds_incompleto_es_rechazado_por_validacion(culqi):
    async def go():
        r = await _negocio_con_clave()
        culqi([])
        res = await _pagar(r, authentication_3DS={"eci": "05"})  # falta cavv y protocolVersion
        assert res.status_code == 422
    asyncio.run(go())
