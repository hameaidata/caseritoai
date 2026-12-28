"""
[v2.1] Planes en tabla, cobro a la cuenta Culqi del plan, minutos de voz por
plan, bloqueo al agotarse (mejorar plan solo para el admin), prueba gratuita
con el plan completo y registro permanente del consumo de IA. Postgres REAL;
Culqi y OpenAI simulados.
"""
import asyncio
import base64
import os
import uuid
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL or os.environ.get("DATABASE_URL") != URL,
                                reason="requiere TEST_DATABASE_URL (y DATABASE_URL igual) con PostgreSQL real")

if URL and os.environ.get("DATABASE_URL") == URL:
    from tests.test_cuenta_v2 import _sql, _cliente, _registrar, _email
    from tests.test_culqi_v2 import culqi, _negocio_con_clave  # noqa: F401  (fixture)

V = "/api/v1"
UN_MINUTO = base64.b64encode(os.urandom(8000 * 60)).decode()   # 60 s según el respaldo de 64 kbps


def _h(t):
    return {"Authorization": f"Bearer {t}"}


class _OpenAIFalso:
    """Transcribe cualquier audio y responde 1 item; usage de tokens fijo."""
    def __init__(self):
        self.modelos = []

        async def transcribir(**kw):
            self.modelos.append(kw["model"])
            return "arroz cinco soles"

        async def completar(**kw):
            self.modelos.append(kw["model"])
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(
                    content='{"items": [{"descripcion": "Arroz", "monto": 5, "confianza": "alta", '
                            '"nombre_buscado": "arroz", "cantidad": 1}]}'))],
                usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=100))
        self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=transcribir))
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=completar))


@pytest.fixture
def openai_falso(monkeypatch):
    from app.services import voz_service
    falso = _OpenAIFalso()
    monkeypatch.setattr(voz_service, "get_openai_client", lambda clave: falso)
    return falso


async def _base():
    """Config del sistema con clave OpenAI y Culqi simuladas; devuelve un token de superadmin."""
    await _negocio_con_clave()
    await _sql("update configuracion_sistema set openai_api_key='sk-test-plataforma', "
               "modelo_transcripcion='whisper-1', modelo_interpretacion='gpt-4o-mini' where id=1")
    async with await _cliente() as c:
        e = _email()
        r = await _registrar(c, e)
    await _sql("update usuarios set es_superadmin=true where email=$1", e)
    return r["access_token"]


async def _plan(c, sa, **kw):
    cuenta = (await c.get(f"{V}/sistema/cuentas-culqi", headers=_h(sa))).json()[0]["id"]
    datos = {"codigo": f"t-{uuid.uuid4().hex[:8]}", "nombre": "Plan de prueba", "dispositivos": 2,
             "precio_cents": 5000, "duracion_dias": 30, "minutos_voz_mes": 2, "cuenta_culqi_id": cuenta,
             "orden": 99, **kw}
    r = await c.post(f"{V}/sistema/planes", headers=_h(sa), json=datos)
    assert r.status_code == 201, r.text
    return r.json()


async def _negocio_activo(plan, dias_desde_inicio=0):
    async with await _cliente() as c:
        e = _email()
        r = await _registrar(c, e)
    neg = uuid.UUID(r["negocio_id"])
    inicio = date.today() - timedelta(days=dias_desde_inicio)
    await _sql("update suscripciones set estado='ACTIVA', plan_id=$2, minutos_voz_mes=$3, fecha_inicio_plan=$4::date, "
               "fecha_vencimiento=current_date + 30 where negocio_id=$1", neg, uuid.UUID(plan["id"]), plan["minutos_voz_mes"], inicio)
    return r, e, neg


async def _voz(c, token, ruta="clientes"):
    return await c.post(f"{V}/{ruta}/voz/interpretar", headers=_h(token), json={"audio_base64": UN_MINUTO})


# ── Planes desde la tabla ────────────────────────────────────────────────────

def test_la_app_ve_solo_planes_activos_con_minutos_y_clave_de_su_cuenta(openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            visible = await _plan(c, sa, nombre="Visible", minutos_voz_mes=300)
            oculto = await _plan(c, sa, nombre="Oculto", activo=False)
            planes = (await c.get(f"{V}/suscripcion/planes")).json()
            return visible, oculto, planes
    visible, oculto, planes = asyncio.run(go())
    ids = {p["id"] for p in planes["planes"]}
    assert visible["id"] in ids and oculto["id"] not in ids
    p = next(p for p in planes["planes"] if p["id"] == visible["id"])
    assert p["minutos_voz_mes"] == 300 and p["culqi_public_key"].startswith("pk_test_")


def test_pago_cobra_el_precio_del_plan_en_su_cuenta_culqi_y_guarda_minutos(culqi, openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            cuenta = await c.post(f"{V}/sistema/cuentas-culqi", headers=_h(sa), json={
                "nombre": "Cuenta B", "modo": "test", "public_key": "pk_test_CUENTAB", "secret_key": "sk_test_CUENTAB"})
            assert cuenta.status_code == 201, cuenta.text
            plan = await _plan(c, sa, precio_cents=7700, dispositivos=4, duracion_dias=45, minutos_voz_mes=500,
                               cuenta_culqi_id=cuenta.json()["id"])
            e = _email()
            r = await _registrar(c, e)
            f = culqi([(201, {"id": "chr_plan_1", "state": "Exitosa"})])
            res = await c.post(f"{V}/suscripcion/pagar", headers=_h(r["access_token"]),
                               json={"culqi_token": "tkn_test_x", "plan_id": plan["id"]})
            neg = uuid.UUID(r["negocio_id"])
            sus = (await _sql("select plan_id, minutos_voz_mes, fecha_vencimiento - current_date d from suscripciones "
                              "where negocio_id=$1", neg, fetch=True))[0]
            pago = (await _sql("select p.monto_cents, p.cuenta_culqi_id, p.plan_id from pagos_suscripcion p "
                               "join suscripciones s on s.id=p.suscripcion_id where s.negocio_id=$1", neg, fetch=True))[0]
            disp = (await _sql("select max_dispositivos m from configuracion_negocio where negocio_id=$1", neg, fetch=True))[0]["m"]
            return res, f.cargos[0], plan, cuenta.json(), sus, pago, disp
    res, cargo, plan, cuenta, sus, pago, disp = asyncio.run(go())
    assert res.status_code == 200, res.text
    assert cargo["amount"] == 7700 and cargo["auth"] == "Bearer sk_test_CUENTAB", "precio y cuenta del plan"
    assert str(sus["plan_id"]) == plan["id"] and sus["minutos_voz_mes"] == 500 and sus["d"] == 45
    assert pago["monto_cents"] == 7700 and str(pago["cuenta_culqi_id"]) == cuenta["id"]
    assert disp == 4
    assert "sk_test_CUENTAB" not in repr(cuenta), "la clave secreta nunca vuelve completa"


def test_no_se_puede_pagar_un_plan_inactivo(culqi, openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            plan = await _plan(c, sa, activo=False)
            r = await _registrar(c, _email())
            culqi([(201, {"id": "chr_x", "state": "Exitosa"})])
            return await c.post(f"{V}/suscripcion/pagar", headers=_h(r["access_token"]),
                                json={"culqi_token": "tkn_test_x", "plan_id": plan["id"]})
    res = asyncio.run(go())
    assert res.status_code == 400 and "no está disponible" in res.json()["detail"]


def test_cuenta_culqi_rechaza_claves_que_no_son_de_culqi(openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            a = await c.post(f"{V}/sistema/cuentas-culqi", headers=_h(sa), json={
                "nombre": "Mala", "modo": "test", "public_key": "pk_test_x1", "secret_key": "sk-svcacct-OPENAI"})
            b = await c.post(f"{V}/sistema/cuentas-culqi", headers=_h(sa), json={
                "nombre": "Mezcla", "modo": "live", "public_key": "pk_test_x1", "secret_key": "sk_live_x1"})
            conf = await c.patch(f"{V}/admin/sistema", headers=_h(sa), json={"culqi_secret_key": "sk-proj-OPENAI"})
            return a.status_code, b.status_code, conf.status_code
    assert asyncio.run(go()) == (422, 400, 400)


def test_solo_el_superadmin_controla_planes(openai_falso):
    async def go():
        await _base()
        async with await _cliente() as c:
            r = await _registrar(c, _email())      # admin de SU negocio, no de la plataforma
            t = r["access_token"]
            return [ (await c.get(f"{V}/sistema/{x}", headers=_h(t))).status_code
                     for x in ("planes", "cuentas-culqi", "modelos-ia", "ia", "consumo-ia")]
    assert asyncio.run(go()) == [403] * 5


def test_config_del_sistema_no_devuelve_claves_completas_y_no_las_pisa(openai_falso):
    async def go():
        sa = await _base()
        await _sql("update configuracion_sistema set openai_api_key='sk-proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ1234' where id=1")
        async with await _cliente() as c:
            leido = (await c.get(f"{V}/admin/sistema", headers=_h(sa))).json()
            await c.patch(f"{V}/admin/sistema", headers=_h(sa), json={"openai_api_key": leido["openai_api_key"]})
            real = (await _sql("select openai_api_key k from configuracion_sistema where id=1", fetch=True))[0]["k"]
            return leido, real
    leido, real = asyncio.run(go())
    assert "ABCDEFGHIJKLMNOPQRSTUVWXYZ" not in leido["openai_api_key"] and leido["openai_api_key"].endswith("1234")
    assert real == "sk-proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ1234", "devolver la clave enmascarada no la reemplaza"


# ── Minutos de voz ───────────────────────────────────────────────────────────

def test_voz_se_bloquea_al_agotar_minutos_y_solo_al_admin_se_le_ofrece_mejorar(openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            plan = await _plan(c, sa, minutos_voz_mes=2, dispositivos=5)
            r, email, neg = await _negocio_activo(plan)
            t = r["access_token"]
            emp_email = _email()
            assert (await c.post(f"{V}/admin/usuarios", headers=_h(t), json={
                "nombre": "Empleado", "email": emp_email, "password": "secreta123"})).status_code in (200, 201)
            emp = (await c.post(f"{V}/auth/login", json={"email": emp_email, "password": "secreta123"})).json()["access_token"]
            r1 = await _voz(c, t)                       # minuto 1
            r2 = await _voz(c, emp, "ventas")           # minuto 2
            r3 = await _voz(c, t, "proveedores")        # agotado
            r4 = await _voz(c, emp)                     # agotado (empleado)
            cupo = (await c.get(f"{V}/suscripcion/consumo-voz", headers=_h(t))).json()
            filas = await _sql("select funcion, segundos_audio, tokens_entrada, costo_usd, exito from consumo_ia "
                               "where negocio_id=$1 order by id", neg, fetch=True)
            return r1, r2, r3, r4, cupo, filas
    r1, r2, r3, r4, cupo, filas = asyncio.run(go())
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    assert r3.status_code == 402 and r3.json()["codigo"] == "VOZ_AGOTADA" and r3.json()["puede_mejorar"] is True
    assert "estado de tu plan" in r3.json()["detail"] and "Mejora" not in r3.json()["detail"]
    assert r4.status_code == 402 and r4.json()["puede_mejorar"] is False and "administrador" in r4.json()["detail"]
    assert cupo["minutos_incluidos"] == 2 and cupo["minutos_usados"] == 2.0 and cupo["agotado"] is True
    assert [f["funcion"] for f in filas] == ["voz_cliente", "voz_venta"], "los bloqueados no consumen"
    # whisper-1 60 s = 0.006 USD + gpt-4o-mini (1000 entrada, 100 salida) = 0.00021 USD
    assert all(float(f["costo_usd"]) == pytest.approx(0.00621, abs=1e-6) for f in filas)


def test_minutos_se_renuevan_en_el_siguiente_ciclo_de_30_dias(openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            plan = await _plan(c, sa, minutos_voz_mes=1)
            r, _, neg = await _negocio_activo(plan, dias_desde_inicio=31)   # ya va en el 2º ciclo
            await _sql("insert into consumo_ia (negocio_id, funcion, segundos_audio, created_at) "
                       "values ($1, 'voz_cliente', 600, now() - interval '5 days')", neg)  # 10 min del ciclo 1
            return (await _voz(c, r["access_token"])).status_code
    assert asyncio.run(go()) == 200


def test_clave_propia_del_negocio_no_tiene_limite_ni_cuenta_como_consumo_de_la_plataforma(openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            plan = await _plan(c, sa, minutos_voz_mes=1)
            r, _, neg = await _negocio_activo(plan)
            await _sql("update configuracion_negocio set openai_api_key='sk-propia-del-negocio' where negocio_id=$1", neg)
            res = [(await _voz(c, r["access_token"])).status_code for _ in range(3)]
            cupo = (await c.get(f"{V}/suscripcion/consumo-voz", headers=_h(r["access_token"]))).json()
            filas = await _sql("select clave_propia from consumo_ia where negocio_id=$1", neg, fetch=True)
            return res, cupo, filas
    res, cupo, filas = asyncio.run(go())
    assert res == [200, 200, 200] and cupo["sin_limite"] is True and cupo["minutos_usados"] == 0
    assert len(filas) == 3 and all(f["clave_propia"] for f in filas)


def test_prueba_gratuita_voz_con_tope_un_celular_y_al_terminar_se_bloquea_todo(openai_falso):
    """[v2.2] 7 días de prueba: voz con tope de minutos (configuracion_sistema.trial_minutos_voz),
    1 celular, sin tope de operaciones. Al terminar: toda la app bloqueada (voz y
    reportes incluidos) aunque la sesión siga abierta, hasta suscribirse."""
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            plan = await _plan(c, sa, minutos_voz_mes=1, dispositivos=1)
            await c.patch(f"{V}/sistema/ia", headers=_h(sa), json={"trial_plan_id": plan["id"], "trial_minutos_voz": 2,
                                                                     "trial_dias": 7})
            e = _email()
            r = await _registrar(c, e)
            neg = uuid.UUID(r["negocio_id"])
            dias_registro = (await _sql("select trial_dias from suscripciones where negocio_id=$1", neg, fetch=True))[0]["trial_dias"]
            await _sql("update suscripciones set estado='TRIAL', trial_inicio=current_date - 1, trial_dias=3, "
                       "trial_ops_por_dia=1 where negocio_id=$1", neg)
            await _sql("update configuracion_negocio set max_dispositivos=null where negocio_id=$1", neg)
            t = r["access_token"]
            voces_r = [await _voz(c, t) for _ in range(3)]                      # tope de 2 min en la prueba
            voces = [v.status_code for v in voces_r]
            cupo = (await c.get(f"{V}/suscripcion/consumo-voz", headers=_h(t))).json()
            await c.patch(f"{V}/sistema/ia", headers=_h(sa), json={"trial_minutos_voz": 60})
            limite = (await c.get(f"{V}/suscripcion/limite", headers=_h(t))).json()
            uno = await c.post(f"{V}/auth/login", json={"email": e, "password": "secreta123"},
                               headers={"X-Device-Id": "dev-primer-celular-01"})
            assert uno.status_code == 200, uno.text
            t = uno.json()["access_token"]
            otro_cel = await c.post(f"{V}/auth/login", json={"email": e, "password": "secreta123"},
                                    headers={"X-Device-Id": "dev-otro-celular-01"})
            # termina la prueba con la sesión abierta
            await _sql("update suscripciones set trial_inicio=current_date - 3 where negocio_id=$1", neg)
            voz_fin = await _voz(c, t)
            rep_fin = await c.get(f"{V}/reportes/contables/resultados?anio=2026&mes=11", headers=_h(t))
            estado = (await _sql("select estado::text e from suscripciones where negocio_id=$1", neg, fetch=True))[0]["e"]
            return voces, voces_r[2].json(), cupo, limite, otro_cel, voz_fin, rep_fin, estado, dias_registro
    voces, agotada, cupo, limite, otro_cel, voz_fin, rep_fin, estado, dias_registro = asyncio.run(go())
    assert dias_registro == 7, "la prueba es de 7 días"
    assert voces == [200, 200, 402], "voz con tope de minutos en la prueba"
    assert agotada["codigo"] == "VOZ_AGOTADA" and "minutos de voz de la prueba" in agotada["detail"]
    assert cupo["es_trial"] and not cupo["sin_limite"] and cupo["minutos_incluidos"] == 2 and cupo["agotado"]
    assert limite["limite_diario"] == 999999
    assert otro_cel.status_code == 409, "la prueba permite 1 celular"
    assert voz_fin.status_code == 402 and rep_fin.status_code == 402, "al terminar se bloquea todo"
    assert estado == "VENCIDA"


def test_cambiar_modelo_y_precio_de_un_plan_no_afecta_lo_ya_pagado(openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            plan = await _plan(c, sa, minutos_voz_mes=2)
            r, _, neg = await _negocio_activo(plan)
            await c.patch(f"{V}/sistema/planes/{plan['id']}", headers=_h(sa), json={"minutos_voz_mes": 0, "precio_cents": 9900})
            malo = await c.patch(f"{V}/sistema/ia", headers=_h(sa), json={"modelo_interpretacion": "whisper-1"})
            ok = await c.patch(f"{V}/sistema/ia", headers=_h(sa), json={"modelo_interpretacion": "gpt-6-luna"})
            voz = await _voz(c, r["access_token"])
            modelo = (await _sql("select modelo_texto from consumo_ia where negocio_id=$1", neg, fetch=True))[0]["modelo_texto"]
            await c.patch(f"{V}/sistema/ia", headers=_h(sa), json={"modelo_interpretacion": "gpt-4o-mini"})
            return malo.status_code, ok.status_code, voz.status_code, modelo
    assert asyncio.run(go()) == (400, 200, 200, "gpt-6-luna")


def test_reporte_de_rentabilidad_por_negocio(culqi, openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            plan = await _plan(c, sa, minutos_voz_mes=10)
            r, _, neg = await _negocio_activo(plan)
            await _voz(c, r["access_token"])
            await _sql("insert into pagos_suscripcion (id, suscripcion_id, monto_cents, moneda, estado) "
                       "select gen_random_uuid(), id, 5000, 'PEN', 'exitoso' from suscripciones where negocio_id=$1", neg)
            rep = (await c.get(f"{V}/sistema/consumo-ia?tipo_cambio=3.5", headers=_h(sa))).json()
            return str(neg), rep
    neg, rep = asyncio.run(go())
    fila = next(f for f in rep["negocios"] if f["negocio_id"] == neg)
    assert fila["minutos_voz"] == 1.0 and fila["cobrado_soles"] == 50.0
    assert fila["costo_ia_soles"] == pytest.approx(0.00621 * 3.5, abs=0.01)
    assert fila["margen_tras_ia_soles"] == pytest.approx(50 - 0.00621 * 3.5, abs=0.01)


def test_el_consumo_de_ia_se_conserva_al_purgar_el_negocio(openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            plan = await _plan(c, sa, minutos_voz_mes=10)
            r, _, neg = await _negocio_activo(plan)
            await _voz(c, r["access_token"])
        from app.db.base import AsyncSessionLocal
        from app.services import cuenta_service
        await _sql("update negocios set eliminacion_programada_para=now() - interval '1 day' where id=$1", neg)
        async with AsyncSessionLocal() as db:
            await cuenta_service.purgar_negocios_vencidos(db)
        return await _sql("select usuario_id, segundos_audio from consumo_ia where negocio_id=$1", neg, fetch=True), \
            await _sql("select 1 from negocios where id=$1", neg, fetch=True)
    consumo, negocio = asyncio.run(go())
    assert not negocio, "el negocio se purgó"
    assert len(consumo) == 1 and consumo[0]["usuario_id"] is None and float(consumo[0]["segundos_audio"]) == 60


# ── Precio automático (trigger de la migración 0015) ─────────────────────────

def test_precio_automatico_sube_con_minutos_dispositivos_y_costos(openai_falso):
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            sim = (await c.get(f"{V}/sistema/precio-simulado?dispositivos=1&minutos=600", headers=_h(sa))).json()
            auto = await _plan(c, sa, dispositivos=1, minutos_voz_mes=600, precio_cents=1, precio_automatico=True)
            manual = await _plan(c, sa, dispositivos=1, minutos_voz_mes=600, precio_cents=3990)
            mas_min = (await c.patch(f"{V}/sistema/planes/{auto['id']}", headers=_h(sa), json={"minutos_voz_mes": 1000})).json()
            mas_disp = (await c.patch(f"{V}/sistema/planes/{auto['id']}", headers=_h(sa), json={"dispositivos": 2})).json()
            forzado = (await c.patch(f"{V}/sistema/planes/{auto['id']}", headers=_h(sa), json={"precio_cents": 100})).json()
            antes = (await c.get(f"{V}/sistema/parametros-precio", headers=_h(sa))).json()
            await c.patch(f"{V}/sistema/parametros-precio", headers=_h(sa), json={"margen_objetivo": 0.25})
            planes = {p["id"]: p for p in (await c.get(f"{V}/sistema/planes", headers=_h(sa))).json()}
            imposible = await c.patch(f"{V}/sistema/parametros-precio", headers=_h(sa), json={"margen_objetivo": 0.9})
            await c.patch(f"{V}/sistema/parametros-precio", headers=_h(sa), json={"margen_objetivo": antes["margen_objetivo"]})
            return sim, auto, manual, mas_min, mas_disp, forzado, planes, imposible
    sim, auto, manual, mas_min, mas_disp, forzado, planes, imposible = asyncio.run(go())
    assert sim["precio_cents"] == 4990 and auto["precio_cents"] == 4990, "precio calculado por la base de datos"
    assert mas_min["precio_cents"] > auto["precio_cents"] and mas_disp["precio_cents"] > mas_min["precio_cents"]
    assert forzado["precio_cents"] == mas_disp["precio_cents"], "un plan automático no acepta precio a mano"
    assert planes[auto["id"]]["precio_cents"] > mas_disp["precio_cents"], "más margen → recalcula"
    assert planes[manual["id"]]["precio_cents"] == 3990, "el precio manual no se toca"
    assert imposible.status_code == 400 and "margen" in imposible.json()["detail"]
    assert all(p["precio_cents"] % 100 == 90 for p in (auto, mas_min, mas_disp))


def test_premio_de_7_dias_por_usar_la_app_una_sola_vez():
    """[v2.2] Si en la prueba carga su inventario y registra ventas, gana 7 días más
    (una sola vez), aunque lo cumpla justo el último día."""
    async def go():
        sa = await _base()
        async with await _cliente() as c:
            await c.patch(f"{V}/sistema/ia", headers=_h(sa), json={"trial_bonus_ventas": 2, "trial_bonus_productos": 1})
            r = await _registrar(c, _email())
            neg, t = uuid.UUID(r["negocio_id"]), r["access_token"]
            await _sql("update suscripciones set estado='TRIAL', trial_inicio=current_date - 6, trial_dias=7, "
                       "trial_bonus_aplicado=false where negocio_id=$1", neg)
            antes = (await c.get(f"{V}/suscripcion/estado", headers=_h(t))).json()
            pid = (await c.post(f"{V}/inventario/productos", headers=_h(t), json={
                "nombre": "Arroz", "precio_venta": 5, "stock_actual": 50})).json()["id"]
            for _ in range(2):
                v = await c.post(f"{V}/ventas", headers=_h(t), json={"tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO",
                                 "detalles": [{"producto_id": pid, "descripcion": "Arroz", "cantidad": 1, "precio_unitario": 5}]})
                assert v.status_code == 201, v.text
            # el último día pasa sin que abra Suscripción: igual no se bloquea, gana el premio
            await _sql("update suscripciones set trial_inicio=current_date - 7 where negocio_id=$1", neg)
            sigue = await c.get(f"{V}/reportes/dashboard/resumen", headers=_h(t), params={"periodo": "hoy", "formato": "json"})
            despues = (await c.get(f"{V}/suscripcion/estado", headers=_h(t))).json()
            otra_vez = (await c.get(f"{V}/suscripcion/estado", headers=_h(t))).json()
            await c.patch(f"{V}/sistema/ia", headers=_h(sa), json={"trial_bonus_ventas": 20, "trial_bonus_productos": 10})
            return antes, sigue, despues, otra_vez
    antes, sigue, despues, otra_vez = asyncio.run(go())
    assert antes["dias_trial_restantes"] == 1 and antes["premio"]["cumple"] is False and antes["premio"]["dias"] == 7
    assert antes["voz_prueba"]["incluidos"] == 60
    assert sigue.status_code == 200, "cumplió la meta: no se bloquea"
    assert despues["estado"] == "TRIAL" and despues["trial_dias"] == 14 and despues["dias_trial_restantes"] == 7
    assert despues["premio"]["aplicado"] is True
    assert otra_vez["trial_dias"] == 14, "el premio se da una sola vez"


def test_sin_usar_la_app_la_prueba_termina_y_avisos_por_correo(monkeypatch):
    from app.services import scheduler_service
    enviados = []

    async def falso(**kw):
        enviados.append(kw)
    monkeypatch.setattr(scheduler_service, "enviar_recordatorio_prueba", falso)

    async def go():
        await _base()
        async with await _cliente() as c:
            e2, e1, ev = _email(), _email(), _email()
            r2, r1, rv = await _registrar(c, e2), await _registrar(c, e1), await _registrar(c, ev)
            for r, ini in ((r2, 5), (r1, 6), (rv, 7)):
                await _sql("update suscripciones set estado='TRIAL', trial_inicio=current_date - $2::int, trial_dias=7, "
                           "recordatorio_2d_enviado=false, recordatorio_1d_enviado=false where negocio_id=$1",
                           uuid.UUID(r["negocio_id"]), ini)
            await scheduler_service.revisar_suscripciones()
            await scheduler_service.revisar_suscripciones()          # corre 2 veces el mismo día: no repite
            vencida = await c.get(f"{V}/clientes", headers=_h(rv["access_token"]))
            return [x for x in enviados if x["to_email"] in (e2, e1, ev)], e2, e1, vencida
    mios, e2, e1, vencida = asyncio.run(go())
    assert sorted((x["to_email"], x["dias_restantes"]) for x in mios) == sorted([(e2, 2), (e1, 1)])
    assert all(x["premio"]["dias"] == 7 and not x["premio"]["aplicado"] for x in mios)
    assert vencida.status_code == 402, "7 días sin usar la app: se bloquea"


def test_claves_de_openai_y_culqi_quedan_cifradas_en_la_bd(openai_falso):
    """[v2.3] Lo que se guarda por el panel queda cifrado; lo antiguo en texto plano
    lo cifra el job diario. La app sigue leyendo las claves en claro."""
    async def go():
        from app.core.cifrado import cifrar_pendientes, PREFIJO
        from app.db.base import AsyncSessionLocal
        from app.services.voz_service import get_openai_api_key
        sa = await _base()
        clave = "sk-proj-" + "Q" * 150 + "Z9Z9"                       # largo real de una clave de OpenAI
        async with await _cliente() as c:
            p = await c.patch(f"{V}/admin/sistema", headers=_h(sa), json={"openai_api_key": clave})
            leido = (await c.get(f"{V}/admin/sistema", headers=_h(sa))).json()
            sk_nueva = await c.post(f"{V}/sistema/cuentas-culqi", headers=_h(sa), json={
                "nombre": "Cuenta cifrada", "modo": "test", "public_key": "pk_test_CIF", "secret_key": "sk_test_CIFRADA123"})
        crudo_sis = (await _sql("select openai_api_key k from configuracion_sistema where id=1", fetch=True))[0]["k"]
        crudo_cta = (await _sql("select secret_key k from cuentas_culqi where public_key='pk_test_CIF'", fetch=True))[0]["k"]
        # una clave propia de negocio pegada a mano por SQL (texto plano) → el job la cifra
        neg = (await _sql("select negocio_id from configuracion_negocio limit 1", fetch=True))[0]["negocio_id"]
        await _sql("update configuracion_negocio set openai_api_key='sk-propia-PLANA' where negocio_id=$1", neg)
        async with AsyncSessionLocal() as db:
            await cifrar_pendientes(db)
            en_claro = await get_openai_api_key(neg, db)
        crudo_neg = (await _sql("select openai_api_key k from configuracion_negocio where negocio_id=$1", neg, fetch=True))[0]["k"]
        await _sql("update configuracion_negocio set openai_api_key=null where negocio_id=$1", neg)
        return p, leido, sk_nueva, crudo_sis, crudo_cta, crudo_neg, en_claro, PREFIJO
    p, leido, sk_nueva, crudo_sis, crudo_cta, crudo_neg, en_claro, PREFIJO = asyncio.run(go())
    assert p.status_code == 200 and sk_nueva.status_code == 201, (p.text, sk_nueva.text)
    assert crudo_sis.startswith(PREFIJO) and "QQQQ" not in crudo_sis
    assert crudo_cta.startswith(PREFIJO) and "CIFRADA" not in crudo_cta
    assert crudo_neg.startswith(PREFIJO) and en_claro == "sk-propia-PLANA"
    assert leido["openai_api_key"].endswith("Z9Z9") and "QQQQQQQQ" not in leido["openai_api_key"]
