"""[v2.2] Fusionar productos duplicados: suma el stock y mueve el historial al que se conserva."""
import asyncio
import os

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
CON_BD = bool(URL) and os.environ.get("DATABASE_URL") == URL
if CON_BD:
    from tests.test_cuenta_v2 import _cliente, _sql
    from tests.test_compras_v2 import _negocio
pytestmark = pytest.mark.skipif(not CON_BD, reason="requiere TEST_DATABASE_URL con PostgreSQL real")
V = "/api/v1"


async def _prod(c, h, **kw):
    base = {"precio_venta": 5, "costo_promedio": 4, "stock_actual": 0}
    r = await c.post(f"{V}/inventario/productos", headers=h, json={**base, **kw})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def test_fusionar_duplicados_suma_stock_y_mueve_historial():
    async def go():
        async with await _cliente() as c:
            h, j = await _negocio(c)
            a = await _prod(c, h, codigo="00001", nombre="Arroz Costeño Graneadito 1kg", stock_actual=10, costo_promedio=4)
            b = await _prod(c, h, nombre="Arroz Costeño 1kg", stock_actual=20, costo_promedio=5)
            # duplicado como el que dejó la carga por Excel antes del arreglo: mismo código
            await _sql("update productos set codigo='1' where id=$1::uuid", b)
            otro = await _prod(c, h, nombre="Pan francés", stock_actual=50)
            sin_cod_1 = await _prod(c, h, nombre="Leche Gloria", stock_actual=3)
            sin_cod_2 = await _prod(c, h, nombre="leche gloria", stock_actual=2)
            venta = await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO",
                "detalles": [{"producto_id": b, "descripcion": "Arroz", "cantidad": 2, "precio_unitario": 5}]})
            grupos = (await c.get(f"{V}/inventario/duplicados", headers=h)).json()
            r = await c.post(f"{V}/inventario/duplicados/fusionar", headers=h,
                             json={"conservar_id": a, "fusionar_ids": [b], "nombre": "Arroz Costeño 1kg"})
            despues = (await c.get(f"{V}/inventario/duplicados", headers=h)).json()
            otra_vez = await c.post(f"{V}/inventario/duplicados/fusionar", headers=h,
                                    json={"conservar_id": a, "fusionar_ids": [b]})
            detalle = (await c.get(f"{V}/ventas/{venta.json()['id']}", headers=h)).json()
            lista = (await c.get(f"{V}/inventario/productos", headers=h)).json()
            return a, b, otro, grupos, r, despues, otra_vez, detalle, lista
    a, b, otro, grupos, r, despues, otra_vez, detalle, lista = asyncio.run(go())
    assert len(grupos) == 2 and {g["motivo"] for g in grupos} == {"mismo código", "mismo nombre"}
    g = next(g for g in grupos if g["motivo"] == "mismo código")
    assert g["stock_total"] == 28                       # 10 + (20 - 2 vendidos)
    p = r.json()
    assert r.status_code == 200 and p["nombre"] == "Arroz Costeño 1kg" and float(p["stock_actual"]) == 28
    assert p["codigo"] == "00001"
    assert len(despues) == 1                            # queda solo el de la leche
    assert otra_vez.status_code == 404                  # el duplicado ya está desactivado
    assert detalle["detalles"][0]["producto_id"] == a   # la venta ahora apunta al conservado
    assert {x["id"] for x in lista} >= {a, otro} and b not in {x["id"] for x in lista}


def test_solo_admin_fusiona():
    async def go():
        async with await _cliente() as c:
            h, j = await _negocio(c)
            await _sql("update usuarios set es_admin=false where id=$1::uuid", j["usuario_id"])
            return (await c.get(f"{V}/inventario/duplicados", headers=h)).status_code
    assert asyncio.run(go()) == 403
