"""
[v2.3] Pago del plan FUERA de la app: enlace firmado (página /pagar de la landing),
cobro con Culqi (simulado) y webhook de respaldo. Contra un Postgres REAL.
"""
import asyncio
import json
import uuid
from datetime import date, timedelta

import pytest

from tests.test_culqi_v2 import URL, culqi, AUTH3DS, pytestmark  # noqa: F401

if URL:
    import os
    if os.environ.get("DATABASE_URL") == URL:
        import httpx
        from app.api.v1.endpoints import suscripcion as mod
        from tests.test_culqi_v2 import _negocio_con_clave, _estado
        from tests.test_cuenta_v2 import _sql, _cliente, _registrar, _email

V = "/api/v1"


async def _enlace(negocio_id: str) -> str:
    """El superadmin genera el enlace desde el panel."""
    async with await _cliente() as c:
        dev = await _registrar(c, _email())
        await _sql("update usuarios set es_superadmin=true where id=$1", uuid.UUID(dev["usuario_id"]))
        try:
            r = await c.post(f"{V}/suscripcion/admin/negocios/{negocio_id}/enlace-pago",
                             headers={"Authorization": f"Bearer {dev['access_token']}"})
        finally:
            await _sql("update usuarios set es_superadmin=false where id=$1", uuid.UUID(dev["usuario_id"]))
    assert r.status_code == 200, r.text
    return r.json()


async def _plan_id() -> str:
    return str((await _sql("select id from planes where codigo='bodega-1'", fetch=True))[0]["id"])


def test_superadmin_genera_enlace_y_la_pagina_ve_solo_lo_necesario(culqi):
    async def go():
        r = await _negocio_con_clave()
        e = await _enlace(r["negocio_id"])
        token = e["url"].split("?t=")[1]
        async with await _cliente() as c:
            ver = await c.get(f"{V}/pagos/enlace/{token}")
            malo = await c.get(f"{V}/pagos/enlace/{'x' * 43}")
        hash_guardado = await _sql("select token_hash from enlaces_pago where negocio_id=$1",
                                   uuid.UUID(r["negocio_id"]), fetch=True)
        return e, token, ver, malo, hash_guardado
    e, token, ver, malo, hash_guardado = asyncio.run(go())
    assert e["url"].startswith("https://caserito.hameraidata.com/pagar?t=") and "pagar" in e["mensaje_whatsapp"]
    assert ver.status_code == 200 and ver.headers["cache-control"] == "no-store"
    d = ver.json()
    assert d["estado"] == "TRIAL" and "•" in d["email"] and d["planes"]
    assert any(p["precio_cents"] == 3990 and p["culqi_public_key"] == "pk_test_SIMULADA" for p in d["planes"])
    assert set(d) == {"negocio", "email", "email_cobro", "estado", "plan_actual", "vence", "enlace_expira", "plan_sugerido_id", "planes"}
    assert "@" in d["email_cobro"] and "•" not in d["email_cobro"]
    assert malo.status_code == 404
    assert hash_guardado[0]["token_hash"] != token and len(hash_guardado[0]["token_hash"]) == 64   # solo el hash


def test_pago_por_enlace_con_3ds_activa_el_plan_y_el_enlace_queda_usado(culqi):
    async def go():
        r = await _negocio_con_clave()
        token = (await _enlace(r["negocio_id"]))["url"].split("?t=")[1]
        plan_id = await _plan_id()
        f = culqi([(200, {"action_code": "REVIEW"}), (201, {"id": "chr_web_1", "state": "Exitosa"})])
        cuerpo = {"plan_id": plan_id, "culqi_token": "tkn_test_web", "device_finger_print_id": "dev-w"}
        async with await _cliente() as c:
            r1 = await c.post(f"{V}/pagos/enlace/{token}/cobrar", json=cuerpo)
            r2 = await c.post(f"{V}/pagos/enlace/{token}/cobrar", json={**cuerpo, "authentication_3DS": AUTH3DS})
            r3 = await c.get(f"{V}/pagos/enlace/{token}")
        return r, f, r1, r2, r3, await _estado(r["negocio_id"])
    r, f, r1, r2, r3, (estado, vence, pagos) = asyncio.run(go())
    assert r1.status_code == 200 and r1.json()["requiere_3ds"] is True
    assert r2.status_code == 200 and r2.json()["requiere_3ds"] is False, r2.text
    assert f.cargos[0]["amount"] == 3990 and f.cargos[1]["authentication_3DS"] == AUTH3DS
    assert f.cargos[0]["metadata"]["negocio_id"] == r["negocio_id"] and f.cargos[0]["metadata"]["origen"] == "web"
    assert estado == "ACTIVA" and vence == date.today() + timedelta(days=30) and pagos == 1
    assert r3.status_code == 410, "el enlace es de un solo uso"


def test_enlace_vencido_no_cobra(culqi):
    async def go():
        r = await _negocio_con_clave()
        token = (await _enlace(r["negocio_id"]))["url"].split("?t=")[1]
        await _sql("update enlaces_pago set expira_en=now() - interval '1 minute' where negocio_id=$1",
                   uuid.UUID(r["negocio_id"]))
        f = culqi([])
        async with await _cliente() as c:
            res = await c.post(f"{V}/pagos/enlace/{token}/cobrar",
                               json={"plan_id": await _plan_id(), "culqi_token": "tkn_test_x"})
        return res, f
    res, f = asyncio.run(go())
    assert res.status_code == 410 and "venció" in res.json()["detail"] and f.cargos == []


def test_solo_el_superadmin_genera_enlaces():
    async def go():
        async with await _cliente() as c:
            r = await _registrar(c, _email())
            return await c.post(f"{V}/suscripcion/admin/negocios/{r['negocio_id']}/enlace-pago",
                                headers={"Authorization": f"Bearer {r['access_token']}"})
    assert asyncio.run(go()).status_code == 403


def test_webhook_verifica_el_cargo_en_culqi_y_activa_una_sola_vez(monkeypatch):
    async def go():
        r = await _negocio_con_clave()
        plan_id = await _plan_id()
        consultas = []

        def handler(request):
            consultas.append((request.method, str(request.url), request.headers.get("authorization")))
            if request.url.path.endswith("/charges/chr_hook_1"):
                return httpx.Response(200, json={"id": "chr_hook_1", "amount": 3990, "currency_code": "PEN",
                                                 "outcome": {"type": "venta_exitosa"},
                                                 "metadata": {"negocio_id": r["negocio_id"], "plan_id": plan_id}})
            return httpx.Response(404, json={})
        real = httpx.AsyncClient
        monkeypatch.setattr(mod.httpx, "AsyncClient",
                            lambda **kw: real(**kw) if "transport" in kw else real(transport=httpx.MockTransport(handler), **kw))
        from app.api.v1.endpoints.pagos_web import token_webhook
        hook = f"{V}/pagos/webhook/culqi?k={token_webhook()}"
        evento = {"object": "event", "type": "charge.creation.succeeded",
                  # el cuerpo podría venir falsificado: solo se usa el id
                  "data": json.dumps({"id": "chr_hook_1", "amount": 1, "metadata": {"negocio_id": str(uuid.uuid4())}})}
        async with await _cliente() as c:
            sin_clave = await c.post(f"{V}/pagos/webhook/culqi", json=evento)
            mala = await c.post(f"{V}/pagos/webhook/culqi?k=otra", json=evento)
            h1 = await c.post(hook, json=evento)
            h2 = await c.post(hook, json=evento)
            falso = await c.post(hook, json={"type": "charge.creation.succeeded", "data": {"id": "chr_no_existe"}})
        return sin_clave, mala, h1, h2, falso, consultas, await _estado(r["negocio_id"])
    sin_clave, mala, h1, h2, falso, consultas, (estado, _, pagos) = asyncio.run(go())
    assert sin_clave.status_code == 401 and mala.status_code == 401, "el webhook exige su clave"
    assert h1.json()["motivo"] == "plan activado" and h2.json()["motivo"] == "ya registrado"
    assert falso.status_code == 200 and falso.json()["motivo"] == "cargo no exitoso"
    assert consultas[0][0] == "GET" and consultas[0][2] == "Bearer sk_test_SIMULADA"
    assert estado == "ACTIVA" and pagos == 1


def test_correos_llevan_el_enlace_de_pago_y_no_mandan_a_pagar_en_la_app(monkeypatch):
    from app.services import email_service
    enviados = []

    async def falso(to, asunto, html, texto):
        enviados.append((asunto, html, texto))
    monkeypatch.setattr(email_service, "enviar_email", falso)
    url = "https://caserito.hameraidata.com/pagar?t=abc"

    async def go():
        await email_service.enviar_recordatorio_vencimiento("a@b.pe", "Ana", 2, date.today(), "Bodega", url_pago=url)
        await email_service.enviar_recordatorio_prueba("a@b.pe", "Ana", 1, date.today(), url_pago=url)
        await email_service.enviar_aviso_plan_vencido("a@b.pe", "Ana", "Bodega", url_pago=url)
        await email_service.enviar_aviso_plan_vencido("a@b.pe", "Ana", "Bodega")
    asyncio.run(go())
    for asunto, html, texto in enviados[:3]:
        assert url in html and url in texto, asunto
    for asunto, html, texto in enviados:
        assert "en la app" not in texto.replace("usando la app", ""), asunto
    assert "WhatsApp" in enviados[3][2] and url not in enviados[3][2]


def test_el_cliente_pide_su_enlace_por_correo_sin_revelar_cuentas(monkeypatch):
    from app.services import email_service
    from app.api.v1.endpoints import pagos_web
    monkeypatch.setattr(pagos_web, "TIEMPO_MINIMO_RESPUESTA", 0)
    enviados = []

    async def falso(to_email, nombre, negocio, url, horas):
        enviados.append((to_email, url))
    monkeypatch.setattr(email_service, "enviar_enlace_pago", falso)

    async def go():
        async with await _cliente() as c:
            correo = _email()
            r = await _registrar(c, correo)
            ok = await c.post(f"{V}/pagos/solicitar-enlace", json={"email": correo.upper()})
            nadie = await c.post(f"{V}/pagos/solicitar-enlace", json={"email": "nadie-" + _email()})
            for _ in range(4):                                     # tope: 3 por hora
                await c.post(f"{V}/pagos/solicitar-enlace", json={"email": correo})
            ver = await c.get(f"{V}/pagos/enlace/{enviados[0][1].split('?t=')[1]}")
            n = await _sql("select count(*) n from enlaces_pago where negocio_id=$1 and origen='web'",
                           uuid.UUID(r["negocio_id"]), fetch=True)
            return correo, ok, nadie, ver, n[0]["n"]
    correo, ok, nadie, ver, n = asyncio.run(go())
    assert ok.status_code == 200 and nadie.status_code == 200 and ok.json() == nadie.json()   # misma respuesta
    assert enviados[0][0] == correo and "/pagar?t=" in enviados[0][1]
    assert ver.status_code == 200
    assert n == 3 and len(enviados) == 3


def test_en_lambda_el_cors_lo_pone_solo_la_function_url():
    """Dos Access-Control-Allow-Origin (FastAPI + Function URL) hacen que el navegador
    bloquee la landing. En Lambda, FastAPI no debe agregar el suyo."""
    import os
    from app.main import app
    from fastapi.middleware.cors import CORSMiddleware
    assert os.environ.get("AWS_LAMBDA_FUNCTION_NAME")
    assert not any(m.cls is CORSMiddleware for m in app.user_middleware)



def test_respuesta_tarda_lo_mismo_exista_o_no_la_cuenta(monkeypatch):
    import time
    from app.services import email_service
    from app.api.v1.endpoints import pagos_web
    monkeypatch.setattr(pagos_web, "TIEMPO_MINIMO_RESPUESTA", 0.4)

    async def lento(*a, **k):
        await asyncio.sleep(0.2)                              # enviar un correo real tarda
    monkeypatch.setattr(email_service, "enviar_enlace_pago", lento)

    async def go():
        async with await _cliente() as c:
            correo = _email()
            await _registrar(c, correo)
            tiempos = []
            for e in (correo, "nadie-" + _email()):
                t = time.monotonic()
                await c.post(f"{V}/pagos/solicitar-enlace", json={"email": e})
                tiempos.append(time.monotonic() - t)
            return tiempos
    existe, no_existe = asyncio.run(go())
    assert existe >= 0.4 and no_existe >= 0.4 and abs(existe - no_existe) < 0.15


def test_dos_pestanas_no_cobran_dos_veces_y_un_rechazo_libera_el_enlace(culqi):
    async def go():
        r = await _negocio_con_clave()
        token = (await _enlace(r["negocio_id"]))["url"].split("?t=")[1]
        plan_id = await _plan_id()
        f = culqi([(402, {"user_message": "Fondos insuficientes"}),          # pestaña 1, tarjeta A: rechazo
                   (200, {"action_code": "REVIEW"}),                        # pestaña 1, tarjeta B: pide 3DS
                   (201, {"id": "chr_web_doble", "state": "Exitosa"})])     # reintento 3DS
        url = f"{V}/pagos/enlace/{token}/cobrar"
        async with await _cliente() as c:
            rechazo = await c.post(url, json={"plan_id": plan_id, "culqi_token": "tkn_A"})
            pide3ds = await c.post(url, json={"plan_id": plan_id, "culqi_token": "tkn_B"})   # el rechazo liberó el enlace
            otra_pestana = await c.post(url, json={"plan_id": plan_id, "culqi_token": "tkn_C"})
            reintento = await c.post(url, json={"plan_id": plan_id, "culqi_token": "tkn_B", "authentication_3DS": AUTH3DS})
        return rechazo, pide3ds, otra_pestana, reintento, f, await _estado(r["negocio_id"])
    rechazo, pide3ds, otra_pestana, reintento, f, (estado, _, pagos) = asyncio.run(go())
    assert rechazo.status_code == 402
    assert pide3ds.status_code == 200 and pide3ds.json()["requiere_3ds"] is True
    assert otra_pestana.status_code == 409 and "en curso" in otra_pestana.json()["detail"]
    assert reintento.status_code == 200 and reintento.json()["requiere_3ds"] is False, reintento.text
    assert len(f.cargos) == 3 and estado == "ACTIVA" and pagos == 1, "la otra pestaña nunca llegó a Culqi"


def test_clave_secreta_de_culqi_se_guarda_cifrada(culqi):
    async def go():
        from app.core.cifrado import cifrar_pendientes, PREFIJO
        from app.db.base import AsyncSessionLocal
        r = await _negocio_con_clave()                              # deja sk_test_SIMULADA en texto plano
        async with AsyncSessionLocal() as db:
            n = await cifrar_pendientes(db)
        crudo = await _sql("select secret_key from cuentas_culqi", fetch=True)
        f = culqi([(201, {"id": "chr_cifrado", "state": "Exitosa"})])
        async with await _cliente() as c:
            res = await c.post(f"{V}/suscripcion/pagar", headers={"Authorization": f"Bearer {r['access_token']}"},
                               json={"culqi_token": "tkn_test_c", "num_dispositivos": 1})
        return n, crudo, f, res, PREFIJO
    n, crudo, f, res, PREFIJO = asyncio.run(go())
    assert n >= 1 and all(x["secret_key"].startswith(PREFIJO) for x in crudo if x["secret_key"])
    assert all("SIMULADA" not in (x["secret_key"] or "") for x in crudo), "en la BD no queda en claro"
    assert res.status_code == 200 and f.cargos[0]["auth"] == "Bearer sk_test_SIMULADA", "en Python se lee en claro"


def test_superadmin_ve_la_url_del_webhook_con_su_clave():
    async def go():
        from app.api.v1.endpoints.pagos_web import token_webhook
        async with await _cliente() as c:
            dev = await _registrar(c, _email())
            h = {"Authorization": f"Bearer {dev['access_token']}"}
            normal = await c.get(f"{V}/sistema/webhook-culqi", headers=h)
            await _sql("update usuarios set es_superadmin=true where id=$1", uuid.UUID(dev["usuario_id"]))
            try:
                sa = await c.get(f"{V}/sistema/webhook-culqi", headers=h)
            finally:
                await _sql("update usuarios set es_superadmin=false where id=$1", uuid.UUID(dev["usuario_id"]))
        return normal, sa, token_webhook()
    normal, sa, k = asyncio.run(go())
    assert normal.status_code == 403
    assert sa.status_code == 200 and sa.json()["url"].endswith(f"/api/v1/pagos/webhook/culqi?k={k}") and len(k) >= 32
