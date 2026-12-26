"""
[v2.2] Registro de compras más simple: datos de la última compra para llenar la
línea sola, dictado que completa lo que no se dijo y precio de venta al guardar.
"""
import asyncio

from tests.test_compras_v2 import CON_BD, HOY, V, _negocio, pytestmark  # noqa: F401

if CON_BD:
    from tests.test_cuenta_v2 import _cliente


def test_borrador_de_voz_acepta_lineas_sin_precio_ni_factor():
    from app.services.compras_ia import borrador_desde_json
    d = {"lineas": [{"descripcion": "Inca Kola 500 ml", "cantidad": 2, "presentacion": "CAJA",
                     "precio_unitario": None, "unidades_por_presentacion": None},
                    {"descripcion": "Azúcar", "cantidad": 5, "precio_unitario": 4.2, "unidades_por_presentacion": 1}]}
    voz = borrador_desde_json(d, "VOZ")
    doc = borrador_desde_json(d, "DOCUMENTO")
    assert [(l.descripcion, l.costo_unitario, l.factor) for l in voz.lineas] == [
        ("Inca Kola 500 ml", 0.0, None), ("Azúcar", 4.2, 1)]
    assert [l.descripcion for l in doc.lineas] == ["Azúcar"]   # un documento sin precio no se adivina


def test_ultima_compra_llena_la_linea_y_el_precio_nuevo_se_aplica():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            pid = (await c.post(f"{V}/inventario/productos", headers=h,
                                json={"nombre": "Inca Kola 500 ml", "precio_venta": 2.5})).json()["id"]
            vacio = (await c.get(f"{V}/compras/productos/{pid}/ultima-compra", headers=h)).json()
            compra = {"proveedor": {"ruc": "20115190165", "nombre": "DISTRIBUIDORA LIMA SAC"},
                      "tipo_comprobante": "BOLETA", "serie": "B001", "numero": "77", "fecha_emision": str(HOY),
                      "condicion": "CONTADO", "lineas": [{
                          "producto_id": pid, "codigo_proveedor": "IK5", "descripcion": "INCA KOLA 500ML X24",
                          "presentacion": "CAJA", "cantidad": 2, "factor": 24, "costo_unitario": 36,
                          "destino": "INVENTARIO", "precio_venta": 2.8}]}
            r = await c.post(f"{V}/compras", headers=h, json=compra)
            prov_id = r.json()["proveedor_id"]
            info = (await c.get(f"{V}/compras/productos/{pid}/ultima-compra", headers=h,
                                params={"proveedor_id": prov_id})).json()
            prod = (await c.get(f"{V}/inventario/productos/{pid}", headers=h)).json()
            # Dictado: "dos cajas de inca kola" (sin precio ni unidades por caja)
            b = (await c.post(f"{V}/compras/borrador", headers=h, json={
                "proveedor_id": prov_id, "origen": "VOZ", "lineas": [
                    {"descripcion": "inca kola", "cantidad": 2, "costo_unitario": 0, "factor": None},
                    {"descripcion": "galletas soda", "cantidad": 3, "costo_unitario": 0}]})).json()
            return vacio, r, info, prod, b, pid
    vacio, r, info, prod, b, pid = asyncio.run(go())
    assert vacio["ultima"] is None and vacio["producto"]["precio_venta"] == 2.5
    assert r.status_code == 201, r.text
    u = info["ultima"]
    assert u["mismo_proveedor"] and u["factor"] == 24 and u["costo_presentacion"] == 36
    assert abs(u["costo_unidad"] - 1.5) < 1e-6 and u["codigo_proveedor"] == "IK5" and u["presentacion"] == "CAJA"
    assert info["producto"]["stock_actual"] == 48
    assert prod["precio_venta"] == 2.8          # el precio elegido al guardar queda en el producto
    l1, l2 = b["lineas"]
    assert l1["producto_id"] == pid and l1["factor"] == 24 and l1["costo_unitario"] == 36
    assert l1["codigo_proveedor"] == "IK5" and l1["destino"] == "INVENTARIO"
    assert any("última compra" in a for a in b["avisos"])
    assert l2["producto_id"] is None and any("Falta el precio" in a for a in b["avisos"])
