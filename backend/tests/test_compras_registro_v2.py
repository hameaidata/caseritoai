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


def test_anular_compra_pagada_dice_cuanto_devuelve_o_descuenta_y_comprobante_unico():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            pid = (await c.post(f"{V}/inventario/productos", headers=h,
                                json={"nombre": "Azúcar 1 kg", "precio_venta": 5})).json()["id"]
            p = (await c.post(f"{V}/proveedores", headers=h, json={"nombre": "Molino Sur"})).json()
            linea = {"producto_id": pid, "descripcion": "Azúcar", "cantidad": 10, "factor": 1, "costo_unitario": 4}
            base = {"proveedor_id": p["id"], "fecha_emision": str(HOY)}
            contado = (await c.post(f"{V}/compras", headers=h, json={**base, "tipo_comprobante": "BOLETA", "serie": "B001",
                       "numero": "5", "condicion": "CONTADO", "lineas": [linea]})).json()
            # El mismo número no puede volver a entrar, ni como factura ni con ceros delante
            dup_factura = await c.post(f"{V}/compras", headers=h, json={**base, "tipo_comprobante": "FACTURA", "serie": "b001",
                                       "numero": "0005", "condicion": "CREDITO", "total": 10})
            existe = (await c.get(f"{V}/compras/comprobante-existe", headers=h,
                                  params={"proveedor_id": p["id"], "serie": "B001", "numero": "00005"})).json()
            no_existe = (await c.get(f"{V}/compras/comprobante-existe", headers=h,
                                     params={"proveedor_id": p["id"], "serie": "B001", "numero": "6"})).json()
            # Pagada al contado: al anular, el proveedor devuelve S/40 y el stock sale
            vista = (await c.get(f"{V}/compras/{contado['id']}/anulacion", headers=h)).json()
            anula = (await c.delete(f"{V}/compras/{contado['id']}", headers=h)).json()
            stock = (await c.get(f"{V}/inventario/productos/{pid}", headers=h)).json()["stock_actual"]
            prov1 = (await c.get(f"{V}/proveedores/{p['id']}", headers=h)).json()
            reingreso = await c.post(f"{V}/compras", headers=h, json={**base, "tipo_comprobante": "BOLETA", "serie": "B001",
                                     "numero": "5", "condicion": "CREDITO", "total": 30})
            # Crédito pagado en parte + otra deuda: lo pagado se DESCUENTA de la otra compra
            a = (await c.post(f"{V}/compras", headers=h, json={**base, "tipo_comprobante": "FACTURA", "serie": "F001",
                              "numero": "1", "condicion": "CREDITO", "total": 100})).json()
            await c.post(f"{V}/compras/pagos", headers=h, json={"proveedor_id": p["id"], "monto": 60, "compra_id": a["id"]})
            vista2 = (await c.get(f"{V}/compras/{a['id']}/anulacion", headers=h)).json()
            anula2 = (await c.delete(f"{V}/compras/{a['id']}", headers=h, params={"reembolso": "DESCONTAR"})).json()
            prov2 = (await c.get(f"{V}/proveedores/{p['id']}", headers=h)).json()
            otra = (await c.get(f"{V}/compras/{reingreso.json()['id']}", headers=h)).json()
            return (dup_factura, existe, no_existe, vista, anula, stock, prov1, reingreso, vista2, anula2, prov2, otra)
    (dup_factura, existe, no_existe, vista, anula, stock, prov1, reingreso, vista2, anula2, prov2, otra) = asyncio.run(go())
    assert dup_factura.status_code == 409 and "no repite" in dup_factura.json()["detail"]
    assert existe["existe"] and existe["comprobante"] == "B001-5" and existe["tipo_comprobante"] == "BOLETA"
    assert no_existe == {"existe": False}
    assert vista["pagado"] == 40 and vista["deuda_que_se_anula"] == 0 and vista["productos"][0]["cantidad"] == 10
    assert anula["reembolso"] == 40 and anula["descontado"] == 0 and stock == 0 and prov1["saldo"] == 0
    assert reingreso.status_code == 201, reingreso.text        # anulada, la serie-número queda libre
    assert vista2["pagado"] == 60 and vista2["deuda_que_se_anula"] == 40 and vista2["otra_deuda"] == 30
    assert vista2["se_puede_descontar"] == 30
    assert anula2["descontado"] == 30 and anula2["reembolso"] == 30      # 30 cubre la otra compra, 30 los devuelve
    assert otra["estado"] == "PAGADA" and prov2["saldo"] == 0
