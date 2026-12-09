"""
[v2.2] Compras sincronizadas con el inventario: destino de cada línea, productos nuevos
bloqueados hasta tener precio, precios pendientes (app y Excel), compras sin productos,
configuración y permisos (empleados solo ven la lista de proveedores).
"""
import asyncio
import io
import os
import uuid
from datetime import date

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
CON_BD = bool(URL) and os.environ.get("DATABASE_URL") == URL
if CON_BD:
    from tests.test_cuenta_v2 import _sql, _cliente
    from tests.test_compras_v2 import _negocio
pytestmark = pytest.mark.skipif(not CON_BD, reason="requiere TEST_DATABASE_URL con PostgreSQL real")
V = "/api/v1"


async def _producto(c, h, nombre, precio=0, costo=0, stock=0):
    r = await c.post(f"{V}/inventario/productos", headers=h, json={
        "nombre": nombre, "precio_venta": precio, "costo_promedio": costo, "stock_actual": stock})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _vender(c, h, pid, precio=5):
    return await c.post(f"{V}/ventas", headers=h, json={
        "tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO",
        "detalles": [{"producto_id": pid, "descripcion": "x", "cantidad": 1, "precio_unitario": precio}]})


def test_destinos_producto_nuevo_bloqueado_y_precio_desde_la_compra():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            leche = await _producto(c, h, "Leche Ideal Cremosita 395g", precio=2.5, costo=2.0, stock=10)
            arroz = await _producto(c, h, "Arroz Costeño 1kg", precio=4.0, costo=3.0, stock=5)
            prov = (await c.post(f"{V}/proveedores", headers=h, json={"nombre": "DASUR"})).json()
            borrador = (await c.post(f"{V}/compras/borrador", headers=h, json={
                "proveedor_id": prov["id"], "lineas": [
                    {"descripcion": "IDEAL CREMOSITA MZC LAC X 395 GR.", "cantidad": 24, "costo_unitario": 2.875},
                    {"descripcion": "GALLETA SODA FIELD X 6", "presentacion": "1 PAQUETE", "cantidad": 2, "factor": 6, "costo_unitario": 4.2},
                    {"descripcion": "FLETE", "cantidad": 1, "costo_unitario": 5, "destino": "NO_INVENTARIO"}]})).json()
            compra = await c.post(f"{V}/compras", headers=h, json={
                "proveedor_id": prov["id"], "tipo_comprobante": "OTRO", "condicion": "CREDITO", "lineas": [
                    {"producto_id": leche, "descripcion": "IDEAL", "cantidad": 24, "factor": 1, "costo_unitario": 2.875,
                     "precio_venta": 3.5},
                    {"destino": "NUEVO", "descripcion": "GALLETA SODA FIELD X 6", "presentacion": "1 PAQUETE",
                     "cantidad": 2, "factor": 6, "costo_unitario": 4.2},
                    {"destino": "NUEVO", "descripcion": "Gaseosa Inca Kola 500ml", "cantidad": 12, "factor": 1,
                     "costo_unitario": 1.8, "precio_venta": 2.5},
                    {"destino": "YA_INGRESADO", "producto_id": arroz, "descripcion": "ARROZ COSTEÑO", "cantidad": 5,
                     "factor": 1, "costo_unitario": 3.1},
                    {"destino": "NO_INVENTARIO", "descripcion": "FLETE", "cantidad": 1, "costo_unitario": 5}]})
            cj = compra.json()
            productos = {p["nombre"]: p for p in (await c.get(f"{V}/inventario/productos", headers=h)).json()}
            galleta, gaseosa = productos["GALLETA SODA FIELD X 6"], productos["Gaseosa Inca Kola 500ml"]
            arroz_d = productos["Arroz Costeño 1kg"]
            venta_bloq = await _vender(c, h, galleta["id"])
            fiado_bloq = await c.post(f"{V}/clientes", headers=h, json={"nombre": "Ana", "celular": "999111222"})
            cli = fiado_bloq.json()["id"]
            fiado = await c.post(f"{V}/clientes/{cli}/movimientos", headers=h, json={
                "tipo": "FIADO", "monto": 5, "producto_id": galleta["id"], "cantidad": 1})
            venta_ok = await _vender(c, h, gaseosa["id"], 2.5)
            hist = (await c.get(f"{V}/inventario/productos/{leche}/historial-precios", headers=h)).json()
            kardex_arroz = (await c.get(f"{V}/inventario/productos/{arroz}/kardex", headers=h)).json()
            return borrador, compra, cj, productos["Leche Ideal Cremosita 395g"], galleta, gaseosa, arroz_d, \
                venta_bloq, fiado, venta_ok, hist, kardex_arroz
    (borrador, compra, cj, leche, galleta, gaseosa, arroz, venta_bloq, fiado, venta_ok, hist,
     kardex_arroz) = asyncio.run(go())
    assert [l["destino"] for l in borrador["lineas"]] == ["INVENTARIO", "NUEVO", "NO_INVENTARIO"]
    assert borrador["lineas"][0]["precio_venta_actual"] == 2.5 and borrador["lineas"][0]["costo_actual"] == 2.0
    assert any("vas a vender" in a or "cuestan igual o más" in a for a in borrador["avisos"])   # 2.875 ≥ 2.50
    assert any("bloqueados" in a for a in borrador["avisos"])
    assert compra.status_code == 201, compra.text
    assert cj["inventario_estado"] == "COMPLETO" and cj["productos_sin_precio"] == 1 and cj["lineas_por_asociar"] == 0
    assert leche["precio_venta"] == 3.5 and leche["stock_actual"] == 34 and not leche["precio_pendiente"]
    assert galleta["precio_pendiente"] and galleta["stock_actual"] == 12 and galleta["factor_conversion"] == 6
    assert galleta["unidad_compra"] == "PAQ" and abs(galleta["costo_promedio"] - 0.7) < 1e-6
    assert not gaseosa["precio_pendiente"] and gaseosa["precio_venta"] == 2.5 and gaseosa["stock_actual"] == 12
    assert arroz["stock_actual"] == 5 and all(k["tipo"] != "ENTRADA_COMPRA" for k in kardex_arroz)   # ya lo ingresé
    assert venta_bloq.status_code == 409 and "no tiene precio" in venta_bloq.json()["detail"]
    assert fiado.status_code == 409
    assert venta_ok.status_code == 201, venta_ok.text
    assert hist[0]["precio_anterior"] == 2.5 and hist[0]["precio_nuevo"] == 3.5 and hist[0]["origen"] == "COMPRA"


def test_precios_pendientes_app_excel_y_producto_antiguo_sin_precio():
    from openpyxl import load_workbook

    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            viejo = await _producto(c, h, "Producto viejo sin precio", precio=0, stock=3)     # no se bloquea
            perdida = await _producto(c, h, "Atún Florida", precio=4.0, costo=4.5, stock=2)
            prov = (await c.post(f"{V}/proveedores", headers=h, json={"nombre": "Mayorista"})).json()
            await c.post(f"{V}/compras", headers=h, json={"proveedor_id": prov["id"], "tipo_comprobante": "OTRO", "lineas": [
                {"destino": "NUEVO", "descripcion": "Aceite Primor 1L", "cantidad": 12, "costo_unitario": 7.5},
                {"destino": "NUEVO", "descripcion": "Azúcar Rubia 1kg", "cantidad": 10, "costo_unitario": 3.2}]})
            lista = (await c.get(f"{V}/inventario/precios/pendientes", headers=h)).json()
            pend = (await c.get(f"{V}/compras/pendientes", headers=h)).json()
            venta_viejo = await _vender(c, h, viejo, 1)
            xls = await c.get(f"{V}/inventario/precios/excel", headers=h)
            wb = load_workbook(io.BytesIO(xls.content))
            ws = wb.active
            for fila in ws.iter_rows(min_row=2):
                if fila[1].value == "Aceite Primor 1L":
                    fila[8].value = 9.5
                if fila[1].value == "Azúcar Rubia 1kg":
                    fila[8].value = "abc"
            buf = io.BytesIO()
            wb.save(buf)
            prev = (await c.post(f"{V}/inventario/precios/importar-excel", headers=h,
                                 files={"archivo": ("p.xlsx", buf.getvalue())})).json()
            ok = [f for f in prev if not f["error"]]
            r_excel = (await c.put(f"{V}/inventario/precios", headers=h, json={
                "origen": "EXCEL", "items": [{"producto_id": f["producto_id"], "precio_venta": f["precio_nuevo"]} for f in ok]})).json()
            azucar = next(x for x in lista if x["nombre"] == "Azúcar Rubia 1kg")
            r_app = (await c.put(f"{V}/inventario/precios", headers=h, json={
                "items": [{"producto_id": azucar["producto_id"], "precio_venta": 3.0}]})).json()
            despues = (await c.get(f"{V}/inventario/precios/pendientes", headers=h)).json()
            return lista, pend, venta_viejo, xls, prev, r_excel, r_app, despues
    lista, pend, venta_viejo, xls, prev, r_excel, r_app, despues = asyncio.run(go())
    motivos = {x["nombre"]: x["motivo"] for x in lista}
    assert motivos == {"Aceite Primor 1L": "BLOQUEADO", "Azúcar Rubia 1kg": "BLOQUEADO",
                       "Producto viejo sin precio": "SIN_PRECIO", "Atún Florida": "PERDIDA"}
    assert pend["productos_sin_precio"] == 2 and pend["productos_por_revisar"] == 2
    assert venta_viejo.status_code == 201                                   # el antiguo no se bloquea
    assert xls.status_code == 200
    assert len(prev) == 2 and sum(1 for f in prev if f["error"]) == 1
    assert r_excel["actualizados"] == 1 and r_excel["desbloqueados"] == 1
    assert r_app["desbloqueados"] == 1 and r_app["a_perdida"] == ["Azúcar Rubia 1kg"]        # 3.20 ≥ 3.00
    assert {x["nombre"]: x["motivo"] for x in despues} == {
        "Producto viejo sin precio": "SIN_PRECIO", "Atún Florida": "PERDIDA", "Azúcar Rubia 1kg": "PERDIDA"}


def test_compra_solo_monto_se_completa_despues_y_linea_pendiente_se_resuelve():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            leche = await _producto(c, h, "Leche Gloria 400g", precio=4, costo=3)
            prov = (await c.post(f"{V}/proveedores", headers=h, json={"nombre": "Gloria"})).json()
            rapida = (await c.post(f"{V}/compras", headers=h, json={
                "proveedor_id": prov["id"], "tipo_comprobante": "OTRO", "total": 100, "condicion": "CREDITO"})).json()
            flete = (await c.post(f"{V}/compras", headers=h, json={
                "proveedor_id": prov["id"], "tipo_comprobante": "OTRO", "total": 20})).json()
            pend1 = (await c.get(f"{V}/compras/pendientes", headers=h)).json()
            lista = (await c.get(f"{V}/compras?inventario=PENDIENTE", headers=h)).json()
            no_cuadra = await c.post(f"{V}/compras/{rapida['id']}/lineas", headers=h, json={"lineas": [
                {"producto_id": leche, "descripcion": "Leche", "cantidad": 24, "costo_unitario": 3.2}]})
            completa = await c.post(f"{V}/compras/{rapida['id']}/lineas", headers=h, json={"lineas": [
                {"producto_id": leche, "descripcion": "Leche", "cantidad": 24, "costo_unitario": 3.2},
                {"descripcion": "CAJA SORPRESA", "cantidad": 1, "costo_unitario": 23.2}]})
            linea = next(l for l in completa.json()["lineas"] if l["destino"] == "PENDIENTE")
            resuelta = await c.patch(f"{V}/compras/{rapida['id']}/lineas/{linea['id']}", headers=h, json={
                "destino": "NUEVO", "nombre_producto": "Caja sorpresa", "precio_venta": 30})
            no_aplica = await c.patch(f"{V}/compras/{flete['id']}/inventario", headers=h, json={"estado": "NO_APLICA"})
            pend2 = (await c.get(f"{V}/compras/pendientes", headers=h)).json()
            prod = (await c.get(f"{V}/inventario/productos/{leche}", headers=h)).json()
            return pend1, lista, no_cuadra, completa, resuelta, no_aplica, pend2, prod, rapida
    pend1, lista, no_cuadra, completa, resuelta, no_aplica, pend2, prod, rapida = asyncio.run(go())
    assert rapida["inventario_estado"] == "PENDIENTE" and pend1["compras_sin_productos"] == 2 and len(lista) == 2
    assert no_cuadra.status_code == 422 and "suman" in no_cuadra.json()["detail"]
    assert completa.status_code == 200 and completa.json()["inventario_estado"] == "PENDIENTE"
    r = resuelta.json()
    assert resuelta.status_code == 200 and r["inventario_estado"] == "COMPLETO" and r["productos_sin_precio"] == 0
    assert no_aplica.json()["inventario_estado"] == "NO_APLICA" and pend2["compras_sin_productos"] == 0
    assert prod["stock_actual"] == 24 and abs(prod["costo_promedio"] - 3.2) < 1e-6


def test_configuracion_preguntar_y_anular_producto_nuevo():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            cfg0 = (await c.get(f"{V}/compras/configuracion", headers=h)).json()
            cfg = (await c.put(f"{V}/compras/configuracion", headers=h, json={
                "alerta_perdida": False, "productos_nuevos": "PREGUNTAR", "pedir_precio": False})).json()
            b = (await c.post(f"{V}/compras/borrador", headers=h, json={
                "proveedor": {"nombre": "Nuevo"}, "lineas": [{"descripcion": "COSA RARA", "cantidad": 1, "costo_unitario": 1}]})).json()
            compra = (await c.post(f"{V}/compras", headers=h, json={
                "proveedor": {"nombre": "Otro"}, "tipo_comprobante": "OTRO",
                "lineas": [{"destino": "NUEVO", "descripcion": "Producto efímero", "cantidad": 3, "costo_unitario": 2}]})).json()
            anula = await c.delete(f"{V}/compras/{compra['id']}", headers=h)
            prods = [p["nombre"] for p in (await c.get(f"{V}/inventario/productos", headers=h)).json()]
            return cfg0, cfg, b, anula, prods
    cfg0, cfg, b, anula, prods = asyncio.run(go())
    assert cfg0 == {"alerta_perdida": True, "productos_nuevos": "BLOQUEADOS", "pedir_precio": True}
    assert cfg["productos_nuevos"] == "PREGUNTAR" and b["lineas"][0]["destino"] == "PENDIENTE"
    assert anula.status_code == 204 and "Producto efímero" not in prods


def test_empleado_solo_ve_la_lista_de_proveedores():
    async def go():
        async with await _cliente() as c:
            h, j = await _negocio(c)
            prov = (await c.post(f"{V}/proveedores", headers=h, json={"nombre": "Distribuidora", "dias_credito": 15})).json()
            await c.post(f"{V}/compras", headers=h, json={"proveedor_id": prov["id"], "tipo_comprobante": "OTRO",
                                                          "total": 50, "condicion": "CREDITO"})
            nuevo = (await c.post(f"{V}/compras", headers=h, json={"proveedor_id": prov["id"], "tipo_comprobante": "OTRO",
                     "lineas": [{"destino": "NUEVO", "descripcion": "Chifles", "cantidad": 5, "costo_unitario": 1}]})).json()
            pid = nuevo["lineas"][0]["producto_id"]
            await _sql("update usuarios set es_admin=false where id=$1", uuid.UUID(j["usuario_id"]))
            r = {
                "lista": await c.get(f"{V}/proveedores", headers=h),
                "ficha": await c.get(f"{V}/proveedores/{prov['id']}", headers=h),
                "movs": await c.get(f"{V}/proveedores/{prov['id']}/movimientos", headers=h),
                "crear": await c.post(f"{V}/proveedores", headers=h, json={"nombre": "X"}),
                "compra_vieja": await c.post(f"{V}/proveedores/{prov['id']}/movimientos", headers=h,
                                             json={"tipo": "COMPRA", "monto": 10}),
                "compras": await c.get(f"{V}/compras", headers=h),
                "cxp": await c.get(f"{V}/compras/cuentas-por-pagar", headers=h),
                "catalogos": await c.get(f"{V}/compras/catalogos", headers=h),
                "precios": await c.get(f"{V}/inventario/precios/pendientes", headers=h),
                "desbloquear": await c.patch(f"{V}/inventario/productos/{pid}", headers=h, json={"precio_venta": 2}),
            }
            await _sql("update usuarios set es_admin=true where id=$1", uuid.UUID(j["usuario_id"]))
            return r
    r = asyncio.run(go())
    lista = r["lista"].json()
    assert r["lista"].status_code == 200 and lista[0]["nombre"] == "Distribuidora" and lista[0]["saldo"] is None
    assert r["ficha"].json()["saldo"] is None and r["ficha"].json()["dias_credito"] == 0
    for k in ("movs", "crear", "compra_vieja", "compras", "cxp", "precios", "desbloquear"):
        assert r[k].status_code == 403, (k, r[k].text)
    assert r["catalogos"].status_code == 200
