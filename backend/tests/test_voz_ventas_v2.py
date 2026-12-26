"""
[v2.2] Venta por voz rápida: audio como archivo, contexto con los productos del negocio,
intérprete por reglas (sin segunda llamada a la IA), emparejamiento en el servidor y
apodos aprendidos, cliente de OpenAI reutilizado y respaldo a whisper-1.
"""
import asyncio
import base64
import os
import uuid
from types import SimpleNamespace

import pytest

from app.services.voz_ventas import _Catalogo, _palabras_producto, emparejar, interpretar_reglas

URL = os.environ.get("TEST_DATABASE_URL")
CON_BD = bool(URL) and os.environ.get("DATABASE_URL") == URL
if CON_BD:
    from tests.test_cuenta_v2 import _sql, _cliente
    from tests.test_compras_v2 import _negocio
    from tests.test_culqi_v2 import _negocio_con_clave
con_bd = pytest.mark.skipif(not CON_BD, reason="requiere TEST_DATABASE_URL con PostgreSQL real")
V = "/api/v1"
AUDIO = os.urandom(4000 * 5)      # ~5 s a 32 kbps


# ── Reglas y emparejamiento (sin base de datos) ─────────────────────────────

def _r(t):
    r = interpretar_reglas(t)
    return None if r is None else [(i.nombre_buscado, i.cantidad, i.unidad) for i in r]


def test_reglas_entienden_pedidos_simples():
    assert _r("Dos Inca Kola y un pan") == [("inca kola", 2, None), ("pan", 1, None)]
    assert _r("deme 3 panes, 2 leches gloria y medio kilo de arroz") == [
        ("panes", 3, None), ("leches gloria", 2, None), ("arroz", 0.5, "kg")]
    assert _r("dos gaseosas tres panes") == [("gaseosas", 2, None), ("panes", 3, None)]
    assert _r("media docena de huevos") == [("huevos", 6, None)]
    assert _r("un par de galletas soda") == [("galletas soda", 2, None)]
    assert _r("200 gramos de jamón") == [("jamon", 0.2, "kg")]
    assert _r("aceite primor 1 litro") == [("aceite primor 1 litro", 1, None)]   # la medida es del nombre


def test_reglas_dejan_los_casos_raros_a_la_ia():
    for t in ["-20 inca kolas de 500 ml", "menos 20 inca kola", "Dos Inca Kola a 3 soles", "dos panes, no no, mejor tres", "quítale el arroz", "cinco", "", "y"]:
        assert _r(t) is None, t


def _cat(nombres, alias=None, pop=None, pendiente=()):
    prods = [SimpleNamespace(id=uuid.uuid4(), nombre=n, codigo=None, precio_venta=1,
                             precio_pendiente=n in pendiente) for n in nombres]
    cat = _Catalogo(prods, {}, {})
    for p in prods:
        cat.palabras[p.id] = _palabras_producto(p.nombre)
    por_nombre = {p.nombre: p for p in prods}
    cat.alias.update({k: por_nombre[v].id for k, v in (alias or {}).items()})
    cat.populares.update({por_nombre[k].id: v for k, v in (pop or {}).items()})
    return cat


def _e(q, cat):
    p, puntaje, cand = emparejar(q, cat)
    return (p.nombre if p else None), puntaje, [c.nombre for c in cand]


def test_emparejamiento_por_palabras_medidas_y_parecidos():
    cat = _cat(["Inca Kola 500ml", "Inca Kola 1.5L", "Coca Cola 500ml", "Cocacola 1L", "Pan francés",
                "Leche Gloria 400g", "Leche Ideal 395g", "Aceite Primor 1L", "Fideo Don Vittorio 250g", "Huevos"],
               pop={"Inca Kola 500ml": 40})
    assert _e("inca kola", cat)[0] == "Inca Kola 500ml"          # el más vendido
    assert _e("inca kola 1.5 litros", cat)[0] == "Inca Kola 1.5L"
    assert _e("coca cola 1 litro", cat)[0] == "Cocacola 1L"      # dicho separado, escrito junto
    assert _e("panes", cat)[0] == "Pan francés"
    assert _e("leches gloria", cat)[0] == "Leche Gloria 400g"
    assert _e("fideo don vitorio", cat)[0] == "Fideo Don Vittorio 250g"
    assert _e("huevos", cat)[1] == 100
    assert _e("gaseosa", cat)[0] is None


def test_presentacion_dicha_despues_del_nombre_y_cantidad_al_inicio():
    cat = _cat(["Arroz Costeño 1kg", "Arroz Costeño 5kg", "Inca Kola 500ml"], pop={"Arroz Costeño 1kg": 40})
    frase = "arroz costeño de 1kg, arroz costeño 5 kilos y arroz costeños 5 kg"
    assert [(_e(i.nombre_buscado, cat)[0], i.cantidad) for i in interpretar_reglas(frase)] == [
        ("Arroz Costeño 1kg", 1), ("Arroz Costeño 5kg", 1), ("Arroz Costeño 5kg", 1)]
    sin_comas = interpretar_reglas("dos arroz costeño de cinco kilos tres inca kola")
    assert [(_e(i.nombre_buscado, cat)[0], i.cantidad) for i in sin_comas] == [
        ("Arroz Costeño 5kg", 2), ("Inca Kola 500ml", 3)]
    assert _e("arroz costeno un kilo", cat)[0] == "Arroz Costeño 1kg"
    assert _e("arroz costeno 2 kilos", cat)[0] is None          # no hay presentación de 2 kg: no adivina
    assert _r("medio kilo de arroz") == [("arroz", 0.5, "kg")]


def test_alias_aprendido_y_productos_bloqueados():
    cat = _cat(["Inca Kola 500ml", "Arroz nuevo"], alias={"gaseosa": "Inca Kola 500ml"}, pendiente={"Arroz nuevo"})
    assert _e("gaseosas", cat)[:2] == ("Inca Kola 500ml", 100)
    assert _e("arroz", cat)[0] is None        # sin precio de venta: no se ofrece


def test_cliente_openai_se_reutiliza():
    from app.services import voz_service

    async def dos():
        return voz_service.get_openai_client("sk-a"), voz_service.get_openai_client("sk-a")
    a, b = asyncio.run(dos())
    assert a is b


# ── Endpoints (con base de datos) ───────────────────────────────────────────

class _Falso:
    def __init__(self, texto, items_ia='{"items": []}', falla_modelo=False):
        self.transcripciones, self.completados = [], 0

        async def transcribir(**kw):
            self.transcripciones.append(kw)
            if falla_modelo and kw["model"] != "whisper-1":
                import httpx
                import openai
                req = httpx.Request("POST", "https://api.openai.com/v1/audio/transcriptions")
                raise openai.NotFoundError("model not found", response=httpx.Response(404, request=req), body=None)
            return texto

        async def completar(**kw):
            self.completados += 1
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=items_ia))],
                                   usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20))
        self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=transcribir))
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=completar))


def _usar(monkeypatch, falso):
    from app.services import voz_service
    monkeypatch.setattr(voz_service, "get_openai_client", lambda clave: falso)


async def _tienda(c):
    h, j = await _negocio(c)
    await _negocio_con_clave()        # asegura la fila de configuración del sistema
    await _sql("update configuracion_sistema set openai_api_key='sk-test-plataforma', "
               "modelo_transcripcion='gpt-transcribe', modelo_interpretacion='gpt-4o-mini' where id=1")
    ids = {}
    for n, precio in [("Inca Kola 500ml", 3), ("Pan francés", 0.3), ("Arroz Costeño 1kg", 5)]:
        ids[n] = (await c.post(f"{V}/inventario/productos", headers=h, json={
            "nombre": n, "precio_venta": precio, "costo_promedio": 1, "stock_actual": 50})).json()["id"]
    return h, ids


@con_bd
def test_audio_como_archivo_reglas_sin_ia_de_texto(monkeypatch):
    falso = _Falso("Dos Inca Kola y cuatro panes")
    _usar(monkeypatch, falso)

    async def go():
        async with await _cliente() as c:
            h, ids = await _tienda(c)
            r = await c.post(f"{V}/ventas/voz", headers=h, files={"audio": ("venta.m4a", AUDIO, "audio/m4a")})
            return r, ids
    r, ids = asyncio.run(go())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["fuente"] == "reglas" and falso.completados == 0
    assert [(i["producto_id"], i["cantidad"]) for i in d["items"]] == [
        (ids["Inca Kola 500ml"], 2), (ids["Pan francés"], 4)]
    assert d["items"][0]["precio_venta"] == 3
    kw = falso.transcripciones[0]
    assert kw["model"] == "gpt-transcribe" and "Inca Kola 500ml" in kw["prompt"]


@con_bd
def test_base64_antiguo_y_ia_para_casos_raros(monkeypatch):
    falso = _Falso("dos inca kola a tres soles", '{"items": [{"nombre_buscado": "Inca Kola 500ml", "cantidad": 2}]}')
    _usar(monkeypatch, falso)

    async def go():
        async with await _cliente() as c:
            h, ids = await _tienda(c)
            r = await c.post(f"{V}/ventas/voz/interpretar", headers=h,
                             json={"audio_base64": base64.b64encode(AUDIO).decode()})
            return r, ids
    r, ids = asyncio.run(go())
    d = r.json()
    assert r.status_code == 200 and d["fuente"] == "ia" and falso.completados == 1
    assert d["items"][0]["producto_id"] == ids["Inca Kola 500ml"] and d["items"][0]["cantidad"] == 2


@con_bd
def test_texto_simple_no_usa_ia_y_alias_aprendido(monkeypatch):
    falso = _Falso("")
    _usar(monkeypatch, falso)

    async def go():
        async with await _cliente() as c:
            h, ids = await _tienda(c)
            antes = await c.post(f"{V}/ventas/voz", headers=h, data={"texto": "dos gaseosas"})
            ap = await c.post(f"{V}/ventas/voz/aprender", headers=h,
                              json={"alias": "gaseosas", "producto_id": ids["Inca Kola 500ml"]})
            despues = await c.post(f"{V}/ventas/voz", headers=h, data={"texto": "tres gaseosas y un arroz"})
            ajeno = await c.post(f"{V}/ventas/voz/aprender", headers=h,
                                 json={"alias": "algo", "producto_id": str(uuid.uuid4())})
            return antes, ap, despues, ajeno, ids
    antes, ap, despues, ajeno, ids = asyncio.run(go())
    assert antes.status_code == 200 and antes.json()["items"][0]["producto_id"] is None
    assert ap.status_code == 200 and ap.json()["alias"] == "gaseosa"
    d = despues.json()
    assert d["fuente"] == "reglas" and falso.transcripciones == []
    assert d["items"][0]["producto_id"] == ids["Inca Kola 500ml"] and d["items"][0]["confianza"] == "alta"
    assert d["items"][1]["producto_id"] == ids["Arroz Costeño 1kg"]
    assert ajeno.status_code == 404


@con_bd
def test_respaldo_whisper_si_el_modelo_no_existe(monkeypatch):
    falso = _Falso("un pan", falla_modelo=True)
    _usar(monkeypatch, falso)

    async def go():
        async with await _cliente() as c:
            h, _ = await _tienda(c)
            r = await c.post(f"{V}/ventas/voz", headers=h, files={"audio": ("v.m4a", AUDIO, "audio/m4a")})
            grande = await c.post(f"{V}/ventas/voz", headers=h,
                                  files={"audio": ("v.m4a", b"0" * (2 * 1024 * 1024 + 10), "audio/m4a")})
            vacio = await c.post(f"{V}/ventas/voz", headers=h)
            return r, grande, vacio
    r, grande, vacio = asyncio.run(go())
    assert r.status_code == 200 and r.json()["items"][0]["nombre_buscado"] == "pan"
    assert [k["model"] for k in falso.transcripciones] == ["gpt-transcribe", "whisper-1"]
    assert grande.status_code == 413 and vacio.status_code == 400


# ── Fiados por voz: precio del inventario ──────────────────────────────────

@con_bd
def test_fiado_por_voz_toma_el_precio_del_inventario(monkeypatch):
    falso = _Falso("un kilo de arroz y dos inca kola")
    _usar(monkeypatch, falso)
    ia = _Falso("arroz cinco soles y un pan",
                '{"items": [{"descripcion": "Arroz 1 kg", "monto": 5, "producto": "arroz", "cantidad": 1, "confianza": "alta"},'
                ' {"descripcion": "Pan", "monto": 0, "producto": "pan", "cantidad": 1, "confianza": "baja"},'
                ' {"descripcion": "Pago", "monto": 20, "producto": "", "cantidad": 1, "confianza": "alta"}]}')

    async def go():
        async with await _cliente() as c:
            h, ids = await _tienda(c)
            audio = base64.b64encode(AUDIO).decode()
            simple = await c.post(f"{V}/clientes/voz/interpretar", headers=h, json={"audio_base64": audio})
            _usar(monkeypatch, ia)
            con_precio = await c.post(f"{V}/clientes/voz/interpretar", headers=h, json={"audio_base64": audio})
            return simple, con_precio, ids
    simple, con_precio, ids = asyncio.run(go())
    assert simple.status_code == 200, simple.text
    a, b = simple.json()["items"]
    assert falso.completados == 0                              # reglas: sin IA de texto
    assert (a["producto_id"], a["cantidad"], a["monto"]) == (ids["Arroz Costeño 1kg"], 1, 5)
    assert (b["producto_id"], b["cantidad"], b["monto"]) == (ids["Inca Kola 500ml"], 2, 6)
    arroz, pan, pago = con_precio.json()["items"]
    assert arroz["monto"] == 5 and arroz["producto_id"] == ids["Arroz Costeño 1kg"]   # precio dicho: se respeta
    assert pan["monto"] == 0.3 and pan["producto_id"] == ids["Pan francés"]          # no dicho: del inventario
    assert pago["monto"] == 20 and pago["producto_id"] is None


@con_bd
def test_fiado_no_acepta_cantidad_ni_monto_negativos(monkeypatch):
    falso = _Falso("menos veinte inca kola",
                   '{"items": [{"descripcion": "Inca Kola", "monto": 0, "producto": "inca kola 500ml", "cantidad": -20}]}')
    _usar(monkeypatch, falso)

    async def go():
        async with await _cliente() as c:
            h, ids = await _tienda(c)
            cli = (await c.post(f"{V}/clientes", headers=h, json={"nombre": "Rosa", "celular": "988111222"})).json()["id"]
            voz = await c.post(f"{V}/clientes/voz/interpretar", headers=h, json={"texto": "menos veinte inca kola"})
            base = {"tipo": "FIADO", "producto_id": ids["Inca Kola 500ml"], "descripcion": "Inca Kola"}
            neg = await c.post(f"{V}/clientes/{cli}/movimientos", headers=h, json={**base, "monto": 60, "cantidad": -20})
            cero = await c.post(f"{V}/clientes/{cli}/movimientos", headers=h, json={**base, "monto": 3, "cantidad": 0})
            monto_neg = await c.post(f"{V}/clientes/{cli}/movimientos", headers=h, json={**base, "monto": -3, "cantidad": 1})
            ok = await c.post(f"{V}/clientes/{cli}/movimientos", headers=h, json={**base, "monto": 6, "cantidad": 2})
            return voz, neg, cero, monto_neg, ok
    voz, neg, cero, monto_neg, ok = asyncio.run(go())
    it = voz.json()["items"][0]
    assert it["cantidad"] == 20 and it["monto"] == 60 and it["confianza"] == "baja"
    assert neg.status_code == 422 and cero.status_code == 422 and monto_neg.status_code == 422
    assert ok.status_code in (200, 201), ok.text


@con_bd
def test_cobro_no_puede_pasar_de_la_deuda(monkeypatch):
    async def go():
        async with await _cliente() as c:
            h, _ = await _tienda(c)
            cli = (await c.post(f"{V}/clientes", headers=h, json={"nombre": "Lucho", "celular": "988333444"})).json()["id"]
            url = f"{V}/clientes/{cli}/movimientos"
            sin_deuda = await c.post(url, headers=h, json={"tipo": "PAGO", "monto": 5})
            await c.post(url, headers=h, json={"tipo": "FIADO", "monto": 30, "descripcion": "Arroz"})
            de_mas = await c.post(url, headers=h, json={"tipo": "PAGO", "monto": 30.01})
            parcial = await c.post(url, headers=h, json={"tipo": "PAGO", "monto": 10})
            exacto = await c.post(url, headers=h, json={"tipo": "PAGO", "monto": 20})
            saldo = (await c.get(f"{V}/clientes/{cli}", headers=h)).json()["saldo"]
            return sin_deuda, de_mas, parcial, exacto, saldo
    sin_deuda, de_mas, parcial, exacto, saldo = asyncio.run(go())
    assert sin_deuda.status_code == 400 and "no tiene deuda" in sin_deuda.json()["detail"]
    assert de_mas.status_code == 400 and "S/30.00" in de_mas.json()["detail"]
    assert parcial.status_code == 201 and exacto.status_code == 201
    assert float(saldo) == 0


@con_bd
def test_cobro_de_fiado_con_pago_dividido(monkeypatch):
    async def go():
        async with await _cliente() as c:
            h, _ = await _tienda(c)
            cli = (await c.post(f"{V}/clientes", headers=h, json={"nombre": "Maruja", "celular": "988555666"})).json()["id"]
            await c.post(f"{V}/clientes/{cli}/movimientos", headers=h, json={"tipo": "FIADO", "monto": 50, "descripcion": "Abarrotes"})
            url = f"{V}/clientes/{cli}/cobro"
            dividido = await c.post(url, headers=h, json={"pagos": [
                {"metodo": "EFECTIVO", "monto": 20}, {"metodo": "YAPE", "monto": 10, "referencia": "123456"}],
                "descripcion": "Abono"})
            de_mas = await c.post(url, headers=h, json={"pagos": [{"metodo": "PLIN", "monto": 15}, {"metodo": "EFECTIVO", "monto": 6}]})
            fiado = await c.post(url, headers=h, json={"pagos": [{"metodo": "FIADO", "monto": 5}]})
            simple = await c.post(f"{V}/clientes/{cli}/movimientos", headers=h,
                                  json={"tipo": "PAGO", "monto": 20, "metodo_pago": "TARJETA"})
            saldo = (await c.get(f"{V}/clientes/{cli}", headers=h)).json()["saldo"]
            return dividido, de_mas, fiado, simple, saldo
    dividido, de_mas, fiado, simple, saldo = asyncio.run(go())
    assert dividido.status_code == 201, dividido.text
    partes = dividido.json()
    assert [(p["metodo_pago"], p["monto"]) for p in partes] == [("EFECTIVO", 20), ("YAPE", 10)]
    assert partes[0]["grupo_pago"] and partes[0]["grupo_pago"] == partes[1]["grupo_pago"]
    assert partes[1]["referencia"] == "123456" and partes[1]["saldo_resultante"] == 20
    assert de_mas.status_code == 400 and "S/20.00" in de_mas.json()["detail"]      # 21 > 20 de deuda
    assert fiado.status_code == 422                                                # fiado no es medio de cobro
    assert simple.status_code == 201 and simple.json()["metodo_pago"] == "TARJETA"
    assert float(saldo) == 0
