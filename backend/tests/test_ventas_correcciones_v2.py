"""
[v2.2] Ventas: pago dividido (con fiado parcial), correcciones (empleado solo el mismo
día y sin cambiar precios), anulación solo del administrador con motivo, y solicitudes
de anulación del empleado.
"""
import asyncio
import os
import uuid

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
CON_BD = bool(URL) and os.environ.get("DATABASE_URL") == URL
if CON_BD:
    from tests.test_cuenta_v2 import _sql, _cliente
    from tests.test_compras_v2 import _negocio
pytestmark = pytest.mark.skipif(not CON_BD, reason="requiere TEST_DATABASE_URL con PostgreSQL real")
V = "/api/v1"


async def _base(c):
    h, j = await _negocio(c)
    arroz = (await c.post(f"{V}/inventario/productos", headers=h, json={
        "nombre": "Arroz", "precio_venta": 5, "costo_promedio": 3, "stock_actual": 20})).json()["id"]
    leche = (await c.post(f"{V}/inventario/productos", headers=h, json={
        "nombre": "Leche", "precio_venta": 4, "costo_promedio": 3, "stock_actual": 10})).json()["id"]
    cli = (await c.post(f"{V}/clientes", headers=h, json={"nombre": "Doña Rosa", "celular": "988777666"})).json()["id"]
    return h, j, arroz, leche, cli


def _det(pid, cant, precio, nombre="x"):
    return {"producto_id": pid, "descripcion": nombre, "cantidad": cant, "precio_unitario": precio}


async def _stock(c, h, pid):
    return (await c.get(f"{V}/inventario/productos/{pid}", headers=h)).json()["stock_actual"]


async def _saldo(c, h, cli):
    return (await c.get(f"{V}/clientes/{cli}", headers=h)).json()["saldo"]


def _empleado(j, si=True):
    return _sql("update usuarios set es_admin=$2 where id=$1", uuid.UUID(j["usuario_id"]), not si)


def test_pago_dividido_y_fiado_parcial():
    async def go():
        async with await _cliente() as c:
            h, _, arroz, _, cli = await _base(c)
            ok = await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "detalles": [_det(arroz, 10, 5)],
                              "pagos": [{"metodo": "EFECTIVO", "monto": 30}, {"metodo": "YAPE", "monto": 20, "referencia": "123"}]})
            mal = await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "detalles": [_det(arroz, 1, 5)],
                               "pagos": [{"metodo": "EFECTIVO", "monto": 4}]})
            sin_cliente = await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "detalles": [_det(arroz, 2, 5)],
                                       "pagos": [{"metodo": "EFECTIVO", "monto": 6}, {"metodo": "FIADO", "monto": 4}]})
            parcial = await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "cliente_id": cli,
                                   "detalles": [_det(arroz, 2, 5)],
                                   "pagos": [{"metodo": "EFECTIVO", "monto": 6}, {"metodo": "FIADO", "monto": 4}]})
            viejo = await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "metodo_pago": "PLIN",
                                 "detalles": [_det(arroz, 1, 5)]})
            return ok, mal, sin_cliente, parcial, viejo, await _saldo(c, h, cli), await _stock(c, h, arroz)
    ok, mal, sin_cliente, parcial, viejo, saldo, stock = asyncio.run(go())
    v = ok.json()
    assert ok.status_code == 201 and v["metodo_pago"] == "MIXTO" and v["tipo_pago"] == "CONTADO"
    assert sorted((p["metodo"], p["monto"]) for p in v["pagos"]) == [("EFECTIVO", 30), ("YAPE", 20)]
    assert mal.status_code == 422 and "suman" in mal.json()["detail"]
    assert sin_cliente.status_code == 400
    p = parcial.json()
    assert parcial.status_code == 201 and p["monto_fiado"] == 4 and p["tipo_pago"] == "CONTADO" and saldo == 4
    assert viejo.status_code == 201 and viejo.json()["pagos"] == [{"metodo": "PLIN", "monto": 5.0, "referencia": None}]
    assert stock == 20 - 10 - 2 - 1


def test_empleado_corrige_pago_el_mismo_dia_y_no_ventas_anteriores():
    async def go():
        async with await _cliente() as c:
            h, j, arroz, _, cli = await _base(c)
            v1 = (await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO",
                                                               "detalles": [_det(arroz, 2, 5)]})).json()
            v2 = (await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO",
                                                               "detalles": [_det(arroz, 1, 5)]})).json()
            await _sql("update ventas set created_at = now() - interval '2 days' where id=$1", uuid.UUID(v2["id"]))
            await _empleado(j)
            try:
                a_yape = await c.patch(f"{V}/ventas/{v1['id']}/pago", headers=h, json={
                    "pagos": [{"metodo": "YAPE", "monto": 10}], "motivo": "Me equivoqué de método"})
                a_fiado = await c.patch(f"{V}/ventas/{v1['id']}/pago", headers=h, json={
                    "pagos": [{"metodo": "EFECTIVO", "monto": 7}, {"metodo": "FIADO", "monto": 3}], "cliente_id": cli})
                saldo1 = await _saldo(c, h, cli)
                sin_fiado = await c.patch(f"{V}/ventas/{v1['id']}/pago", headers=h, json={"pagos": [{"metodo": "EFECTIVO", "monto": 10}]})
                saldo2 = await _saldo(c, h, cli)
                ayer = await c.patch(f"{V}/ventas/{v2['id']}/pago", headers=h, json={"pagos": [{"metodo": "YAPE", "monto": 5}]})
                lista = (await c.get(f"{V}/ventas", headers=h)).json()
            finally:
                await _empleado(j, False)
            ayer_admin = await c.patch(f"{V}/ventas/{v2['id']}/pago", headers=h, json={"pagos": [{"metodo": "YAPE", "monto": 5}]})
            hist = (await c.get(f"{V}/ventas/{v1['id']}/historial", headers=h)).json()
            return a_yape, a_fiado, saldo1, sin_fiado, saldo2, ayer, ayer_admin, hist, lista, v1, v2
    a_yape, a_fiado, saldo1, sin_fiado, saldo2, ayer, ayer_admin, hist, lista, v1, v2 = asyncio.run(go())
    assert a_yape.status_code == 200 and a_yape.json()["metodo_pago"] == "YAPE" and a_yape.json()["corregida"]
    assert a_fiado.status_code == 200 and a_fiado.json()["monto_fiado"] == 3 and saldo1 == 3
    assert sin_fiado.status_code == 200 and saldo2 == 0
    assert ayer.status_code == 403 and "hoy" in ayer.json()["detail"]
    assert ayer_admin.status_code == 200
    puede = {v["id"]: v["puede_corregir"] for v in lista}
    assert puede[v1["id"]] is True and puede[v2["id"]] is False
    assert [h["tipo"] for h in hist] == ["PAGO", "PAGO", "PAGO"]
    assert hist[-1]["antes"]["pagos"] == [{"metodo": "EFECTIVO", "monto": 10.0}] and hist[-1]["motivo"] == "Me equivoqué de método"


def test_corregir_productos_ajusta_stock_y_el_empleado_no_cambia_precios():
    async def go():
        async with await _cliente() as c:
            h, j, arroz, leche, _ = await _base(c)
            v = (await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO",
                                                              "detalles": [_det(arroz, 3, 5, "Arroz")]})).json()
            await _empleado(j)
            try:
                precio = await c.put(f"{V}/ventas/{v['id']}/productos", headers=h, json={
                    "detalles": [_det(arroz, 3, 4, "Arroz")], "pagos": [{"metodo": "EFECTIVO", "monto": 12}]})
                no_cuadra = await c.put(f"{V}/ventas/{v['id']}/productos", headers=h, json={
                    "detalles": [_det(arroz, 1, 5, "Arroz")], "pagos": [{"metodo": "EFECTIVO", "monto": 15}]})
                ok = await c.put(f"{V}/ventas/{v['id']}/productos", headers=h, json={
                    "detalles": [_det(arroz, 1, 5, "Arroz"), _det(leche, 2, 4, "Leche")],
                    "pagos": [{"metodo": "EFECTIVO", "monto": 10}, {"metodo": "PLIN", "monto": 3}]})
            finally:
                await _empleado(j, False)
            admin_precio = await c.put(f"{V}/ventas/{v['id']}/productos", headers=h, json={
                "detalles": [_det(arroz, 1, 4.5, "Arroz"), _det(leche, 2, 4, "Leche")],
                "pagos": [{"metodo": "EFECTIVO", "monto": 12.5}]})
            kardex = (await c.get(f"{V}/inventario/productos/{arroz}/kardex", headers=h)).json()
            return precio, no_cuadra, ok, admin_precio, await _stock(c, h, arroz), await _stock(c, h, leche), kardex
    precio, no_cuadra, ok, admin_precio, s_arroz, s_leche, kardex = asyncio.run(go())
    assert precio.status_code == 403 and "precio" in precio.json()["detail"]
    assert no_cuadra.status_code == 422
    assert ok.status_code == 200 and ok.json()["total"] == 13 and ok.json()["metodo_pago"] == "MIXTO"
    assert admin_precio.status_code == 200 and admin_precio.json()["total"] == 12.5
    assert s_arroz == 19 and s_leche == 8                                  # 20-3+2 ; 10-2
    assert kardex[0]["tipo"] == "DEVOLUCION_VENTA" and kardex[0]["cantidad"] == 2


def test_anular_solo_admin_con_motivo_y_solicitud_del_empleado():
    async def go():
        async with await _cliente() as c:
            h, j, arroz, _, cli = await _base(c)
            v = (await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "cliente_id": cli,
                              "detalles": [_det(arroz, 4, 5)],
                              "pagos": [{"metodo": "EFECTIVO", "monto": 15}, {"metodo": "FIADO", "monto": 5}]})).json()
            await _empleado(j)
            try:
                borrar = await c.delete(f"{V}/ventas/{v['id']}", headers=h)
                anular = await c.post(f"{V}/ventas/{v['id']}/anular", headers=h, json={"motivo": "error"})
                pedir = await c.post(f"{V}/ventas/{v['id']}/solicitar-anulacion", headers=h, json={"motivo": "Cliente devolvió"})
                otra_vez = await c.post(f"{V}/ventas/{v['id']}/solicitar-anulacion", headers=h, json={"motivo": "otra vez"})
                rechazo_emp = await c.post(f"{V}/ventas/{v['id']}/rechazar-anulacion", headers=h)
            finally:
                await _empleado(j, False)
            pendientes = (await c.get(f"{V}/ventas?solicitudes=true", headers=h)).json()
            rechazo = await c.post(f"{V}/ventas/{v['id']}/rechazar-anulacion", headers=h)
            sin_motivo = await c.post(f"{V}/ventas/{v['id']}/anular", headers=h, json={"motivo": ""})
            ok = await c.post(f"{V}/ventas/{v['id']}/anular", headers=h, json={"motivo": "Producto vencido"})
            stock, saldo = await _stock(c, h, arroz), await _saldo(c, h, cli)
            hist = (await c.get(f"{V}/ventas/{v['id']}/historial", headers=h)).json()
            return borrar, anular, pedir, otra_vez, rechazo_emp, pendientes, rechazo, sin_motivo, ok, stock, saldo, hist, v
    borrar, anular, pedir, otra_vez, rechazo_emp, pendientes, rechazo, sin_motivo, ok, stock, saldo, hist, v = asyncio.run(go())
    assert borrar.status_code == 403 and anular.status_code == 403 and rechazo_emp.status_code == 403
    assert pedir.status_code == 200 and pedir.json()["anulacion_solicitada"] and otra_vez.status_code == 409
    assert [x["id"] for x in pendientes] == [v["id"]]
    assert rechazo.status_code == 200 and not rechazo.json()["anulacion_solicitada"]
    assert sin_motivo.status_code == 422
    assert ok.status_code == 200 and ok.json()["estado"] == "ANULADA" and ok.json()["anulacion_motivo"] == "Producto vencido"
    assert stock == 20 and saldo == 0
    assert [x["tipo"] for x in hist] == ["ANULACION", "RECHAZO_ANULACION", "SOLICITUD_ANULACION"]
