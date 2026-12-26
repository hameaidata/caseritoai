"""
[v2.2] Compras a proveedores: comprobantes, stock y kárdex, cuentas por pagar,
pagos FIFO, anulaciones, Excel, XML y servicio de lectura de documentos, por país.
"""
import asyncio
import io
import os
import uuid
from datetime import date, timedelta

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
CON_BD = bool(URL) and os.environ.get("DATABASE_URL") == URL
if CON_BD:
    from tests.test_cuenta_v2 import _sql, _cliente, _email, _ruc
pytestmark = pytest.mark.skipif(not CON_BD, reason="requiere TEST_DATABASE_URL con PostgreSQL real")
V = "/api/v1"
HOY = __import__("app.services.compras_service", fromlist=["hoy"]).hoy()   # fecha de Lima, como la app

DASUR = [("132", "ACEITE PRIMOR FS 5LT 1BDN", "1 UND", 1, 31.0),
         ("1842", "IDEAL CREMOSITA MZC LAC X 395 GR. PE", "1 CAJA", 24, 2.875),
         ("1628", "CHOCOLATE TAB PASTA S/A SDC TRAD. 100 GR.", "3 UNDS", 3, 3.2),
         ("245", "FIDEO DON VITORIO X 250GR.", "1 PAQUETE", 20, 1.175),
         ("DA1745", "-", "1 UND", 1, 7.0),
         ("426", "MILO ACTIGEN-E X 400 GR.", "1 UND", 1, 14.5)]


def _rut():
    import random
    cuerpo = str(random.randint(50_000_000, 99_999_999))
    r = 11 - sum(int(d) * (2 + i % 6) for i, d in enumerate(reversed(cuerpo))) % 11
    return f"{cuerpo}-" + {11: "0", 10: "K"}.get(r, str(r))


async def _negocio(c, pais="PE"):
    ruc = _ruc() if pais == "PE" else _rut()
    r = await c.post(f"{V}/auth/register", json={
        "negocio": {"nombre": "Bodega C", "celular": "99999999", "ruc": ruc, "pais": pais},
        "usuario": {"nombre": "Dueño", "email": _email(), "password": "secreta123"}})
    assert r.status_code == 201, r.text
    j = r.json()
    await _sql("update suscripciones set estado='ACTIVA', fecha_vencimiento=current_date+30 where negocio_id=$1",
               uuid.UUID(j["negocio_id"]))
    return {"Authorization": f"Bearer {j['access_token']}"}, j


async def _productos(c, h):
    ids = {}
    for nombre in ("Aceite Primor 5L", "Leche Ideal Cremosita 395g", "Chocolate Sol del Cusco 100g",
                   "Fideo Don Vittorio 250g", "Milo Actigen 400g"):
        r = await c.post(f"{V}/inventario/productos", headers=h, json={"nombre": nombre, "precio_venta": 10})
        assert r.status_code == 201, r.text
        ids[nombre] = r.json()["id"]
    return ids


def _boleta(ruc, serie="BO02", numero="001929", condicion="CONTADO", **extra):
    return {"proveedor": {"ruc": ruc, "nombre": "DISTRIBUIDORA ABARROTERA DEL SUR EIRL"},
            "tipo_comprobante": "BOLETA", "serie": serie, "numero": numero, "fecha_emision": str(HOY),
            "condicion": condicion, "total": 154.60,
            "lineas": [{"codigo_proveedor": c, "descripcion": d, "presentacion": p, "cantidad": q, "factor": 1,
                        "costo_unitario": pu} for c, d, p, q, pu in DASUR], **extra}


def test_boleta_al_contado_mueve_stock_kardex_y_queda_pagada():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            prods = await _productos(c, h)
            ruc_prov = "20115190165"
            # Primero: la app reconoce las líneas (borrador), el usuario corrige lo que falte
            b = (await c.post(f"{V}/compras/borrador", headers=h, json={**_boleta(ruc_prov), "lineas": [
                {"descripcion": d, "codigo_proveedor": cod, "cantidad": q, "costo_unitario": pu}
                for cod, d, _, q, pu in DASUR]})).json()
            reconocidos = [l["producto_id"] for l in b["lineas"]]
            body = _boleta(ruc_prov)
            for l, pid in zip(body["lineas"], reconocidos):
                l["producto_id"] = pid
            r = await c.post(f"{V}/compras", headers=h, json=body)
            rep = await c.post(f"{V}/compras", headers=h, json=body)
            compra = r.json()
            leche = (await c.get(f"{V}/inventario/productos/{prods['Leche Ideal Cremosita 395g']}", headers=h)).json()
            kardex = (await c.get(f"{V}/inventario/productos/{prods['Leche Ideal Cremosita 395g']}/kardex", headers=h)).json()
            prov = (await c.get(f"{V}/proveedores/{compra['proveedor_id']}", headers=h)).json()
            # La próxima boleta del mismo proveedor se reconoce por el código 1842
            b2 = (await c.post(f"{V}/compras/borrador", headers=h, json={
                "proveedor_id": compra["proveedor_id"], "lineas": [
                    {"descripcion": "OTRA DESCRIPCION", "codigo_proveedor": "1842", "cantidad": 1, "costo_unitario": 3}]})).json()
            costos = (await c.get(f"{V}/compras/productos/{prods['Leche Ideal Cremosita 395g']}/proveedores", headers=h)).json()
            return b, r, rep, compra, leche, kardex, prov, b2, costos, prods
    b, r, rep, compra, leche, kardex, prov, b2, costos, prods = asyncio.run(go())
    assert b["proveedor_encontrado"] is False and any("Proveedor nuevo" in a for a in b["avisos"])
    por_asociar = [l["descripcion"] for l in b["lineas"] if not l["producto_id"]]
    assert por_asociar == ["CHOCOLATE TAB PASTA S/A SDC TRAD. 100 GR.", "-"]   # el resto se reconoce por nombre
    assert r.status_code == 201, r.text
    assert rep.status_code == 409 and "ya está registrado" in rep.json()["detail"]
    assert compra["comprobante"] == "BO02-1929" and compra["estado"] == "PAGADA" and compra["saldo"] == 0
    assert compra["total"] == 154.6 and compra["lineas_por_asociar"] == 2
    assert leche["stock_actual"] == 24 and abs(leche["costo_promedio"] - 2.875) < 1e-6
    k = kardex[0]
    assert k["tipo"] == "ENTRADA_COMPRA" and k["proveedor_nombre"].startswith("DISTRIBUIDORA") and k["comprobante"] == "BO02-1929"
    assert prov["ruc"] == "20115190165" and prov["saldo"] == 0
    assert b2["lineas"][0]["producto_id"] == prods["Leche Ideal Cremosita 395g"] and b2["proveedor_encontrado"]
    assert costos[0]["ultimo_costo"] == 2.875 and costos[0]["codigo_proveedor"] == "1842"


def test_credito_pagos_fifo_alertas_y_estado_de_cuenta():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            p = (await c.post(f"{V}/proveedores", headers=h, json={"nombre": "Mayorista", "ruc": _ruc(),
                                                                  "dias_credito": 15})).json()
            base = {"proveedor_id": p["id"], "tipo_comprobante": "FACTURA", "condicion": "CREDITO"}
            vieja = (await c.post(f"{V}/compras", headers=h, json={**base, "serie": "F001", "numero": "10", "total": 100,
                                                                  "fecha_emision": str(HOY - timedelta(days=20))})).json()
            nueva = (await c.post(f"{V}/compras", headers=h, json={**base, "serie": "F001", "numero": "11", "total": 200,
                                                                  "fecha_emision": str(HOY)})).json()
            excede = await c.post(f"{V}/compras/pagos", headers=h, json={"proveedor_id": p["id"], "monto": 301})
            fifo = (await c.post(f"{V}/compras/pagos", headers=h, json={"proveedor_id": p["id"], "monto": 120,
                                                                       "medio_pago": "YAPE", "numero_operacion": "778"})).json()
            dirigido = (await c.post(f"{V}/compras/pagos", headers=h, json={"proveedor_id": p["id"], "monto": 50,
                                                                           "compra_id": nueva["id"]})).json()
            cxp = (await c.get(f"{V}/compras/cuentas-por-pagar", headers=h)).json()
            ec = (await c.get(f"{V}/compras/estado-cuenta/{p['id']}", headers=h)).json()
            xlsx = await c.get(f"{V}/compras/estado-cuenta/{p['id']}?formato=xlsx", headers=h)
            pendientes = (await c.get(f"{V}/compras?proveedor_id={p['id']}&estado=POR_PAGAR", headers=h)).json()
            # Anular: la compra con pagos no se puede; primero el pago
            no = await c.delete(f"{V}/compras/{nueva['id']}", headers=h)
            await c.delete(f"{V}/compras/pagos/{dirigido['id']}", headers=h)
            sigue = await c.delete(f"{V}/compras/{nueva['id']}", headers=h)   # aún tiene parte del pago FIFO
            await c.delete(f"{V}/compras/pagos/{fifo['id']}", headers=h)
            si = await c.delete(f"{V}/compras/{nueva['id']}", headers=h)
            prov = (await c.get(f"{V}/proveedores/{p['id']}", headers=h)).json()
            vieja_d = (await c.get(f"{V}/compras/{vieja['id']}", headers=h)).json()
            return vieja, nueva, excede, fifo, dirigido, cxp, ec, xlsx, pendientes, no, si, prov, sigue, vieja_d
    vieja, nueva, excede, fifo, dirigido, cxp, ec, xlsx, pendientes, no, si, prov, sigue, vieja_d = asyncio.run(go())
    assert vieja["fecha_vencimiento"] == str(HOY - timedelta(days=5)) and vieja["estado"] == "VENCIDA"
    assert nueva["fecha_vencimiento"] == str(HOY + timedelta(days=15))
    assert nueva["impuesto"] == 30.51 and nueva["subtotal"] == 169.49           # IGV 18 % incluido
    assert excede.status_code == 400
    assert [a["monto"] for a in fifo["aplicaciones"]] == [100, 20]              # primero la más antigua
    assert dirigido["aplicaciones"][0]["compra_id"] == nueva["id"]
    assert cxp["deuda_total"] == 130 and cxp["vencido_total"] == 0
    assert ec["total_compras"] == 300 and ec["total_pagos"] == 170 and ec["saldo_final"] == 130
    assert [m["tipo"] for m in ec["movimientos"]] == ["COMPRA", "COMPRA", "PAGO", "PAGO"]
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    assert len(pendientes) == 1 and pendientes[0]["saldo"] == 130 and pendientes[0]["estado"] == "PARCIAL"
    assert no.status_code == 409 and sigue.status_code == 409 and si.status_code == 204
    assert prov["saldo"] == 100 and vieja_d["pagado"] == 0 and vieja_d["estado"] == "VENCIDA"


def test_alerta_vencida_y_anulacion_bloqueada_si_ya_se_vendio():
    async def go():
        async with await _cliente() as c:
            h, j = await _negocio(c)
            pid = (await c.post(f"{V}/inventario/productos", headers=h, json={"nombre": "Arroz", "precio_venta": 5,
                                                                              "stock_actual": 10, "costo_promedio": 3})).json()["id"]
            p = (await c.post(f"{V}/proveedores", headers=h, json={"nombre": "Molino"})).json()
            compra = (await c.post(f"{V}/compras", headers=h, json={
                "proveedor_id": p["id"], "tipo_comprobante": "FACTURA", "serie": "F002", "numero": "7",
                "condicion": "CREDITO", "fecha_emision": str(HOY - timedelta(days=40)),
                "fecha_vencimiento": str(HOY - timedelta(days=10)),
                "lineas": [{"producto_id": pid, "descripcion": "Arroz", "cantidad": 10, "factor": 1, "costo_unitario": 5}]})).json()
            prod = (await c.get(f"{V}/inventario/productos/{pid}", headers=h)).json()
            cxp = (await c.get(f"{V}/compras/cuentas-por-pagar", headers=h)).json()
            await _sql("update productos set stock_actual = 4 where id = $1", uuid.UUID(pid))   # se vendió parte
            no = await c.delete(f"{V}/compras/{compra['id']}", headers=h)
            await _sql("update productos set stock_actual = 20 where id = $1", uuid.UUID(pid))
            si = await c.delete(f"{V}/compras/{compra['id']}", headers=h)
            prod2 = (await c.get(f"{V}/inventario/productos/{pid}", headers=h)).json()
            return compra, prod, cxp, no, si, prod2
    compra, prod, cxp, no, si, prod2 = asyncio.run(go())
    assert compra["estado"] == "VENCIDA" and compra["dias_para_vencer"] == -10
    assert prod["stock_actual"] == 20 and prod["costo_promedio"] == 4                 # (10·3 + 10·5) / 20
    assert cxp["vencido_total"] == 50 and cxp["alertas"][0]["tipo"] == "VENCIDA" and cxp["alertas"][0]["dias"] == -10
    assert no.status_code == 409 and "ya vendiste" in no.json()["detail"]
    assert si.status_code == 204 and prod2["stock_actual"] == 10 and prod2["costo_promedio"] == 3


def test_linea_por_asociar_entra_al_stock_al_asociarla():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            pid = (await c.post(f"{V}/inventario/productos", headers=h, json={"nombre": "Galleta", "precio_venta": 1,
                                                                              "factor_conversion": 12})).json()["id"]
            compra = (await c.post(f"{V}/compras", headers=h, json={
                "proveedor": {"nombre": "Proveedor sin RUC"}, "tipo_comprobante": "OTRO",
                "lineas": [{"descripcion": "GALLETA XYZ", "cantidad": 2, "costo_unitario": 24}]})).json()
            antes = (await c.get(f"{V}/inventario/productos/{pid}", headers=h)).json()["stock_actual"]
            linea = compra["lineas"][0]["id"]
            r = (await c.patch(f"{V}/compras/{compra['id']}/lineas/{linea}", headers=h,
                               json={"producto_id": pid, "factor": 12})).json()
            despues = (await c.get(f"{V}/inventario/productos/{pid}", headers=h)).json()
            return compra, antes, r, despues
    compra, antes, r, despues = asyncio.run(go())
    assert compra["lineas_por_asociar"] == 1 and antes == 0
    assert r["lineas_por_asociar"] == 0 and r["lineas"][0]["cantidad_stock"] == 24   # 2 cajas × 12
    assert despues["stock_actual"] == 24 and despues["costo_promedio"] == 2


def test_chile_rut_moneda_y_comprobantes_del_pais():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c, "CL")
            cat = (await c.get(f"{V}/compras/catalogos", headers=h)).json()
            rut = _rut()
            ok = await c.post(f"{V}/compras", headers=h, json={
                "proveedor": {"ruc": rut, "nombre": "Distribuidora SpA"}, "tipo_comprobante": "GUIA",
                "numero": "4521", "condicion": "CREDITO", "total": 59500})
            usd_sin_tc = await c.post(f"{V}/compras", headers=h, json={
                "proveedor": {"ruc": rut, "nombre": "Distribuidora SpA"}, "tipo_comprobante": "FACTURA",
                "numero": "88", "moneda": "USD", "total": 100})
            usd = await c.post(f"{V}/compras", headers=h, json={
                "proveedor": {"ruc": rut, "nombre": "Distribuidora SpA"}, "tipo_comprobante": "FACTURA",
                "numero": "88", "moneda": "USD", "tipo_cambio": 950, "total": 100, "condicion": "CREDITO"})
            boleta_pe = await c.post(f"{V}/compras", headers=h, json={
                "proveedor": {"ruc": "20115190165", "nombre": "X"}, "tipo_comprobante": "BOLETA", "total": 10})
            mal_rut = await c.post(f"{V}/proveedores", headers=h, json={"nombre": "Y", "ruc": "11.111.111-2"})
            return cat, ok, usd_sin_tc, usd, boleta_pe, mal_rut
    cat, ok, usd_sin_tc, usd, boleta_pe, mal_rut = asyncio.run(go())
    assert cat["moneda"] == "CLP" and cat["impuesto"] == "IVA" and cat["tasa_impuesto"] == 0.19 and cat["etiqueta_id"] == "RUT"
    assert "GUIA" in [t["codigo"] for t in cat["comprobantes"]]
    assert ok.status_code == 201, ok.text
    assert usd_sin_tc.status_code == 422 and "tipo de cambio" in usd_sin_tc.json()["detail"]
    u = usd.json()
    assert usd.status_code == 201 and u["total"] == 95000 and u["monto_moneda"] == 100 and u["moneda"] == "USD"
    assert u["impuesto"] == 15171.5                                                # IVA del comprobante (15.97 USD) × 950
    assert boleta_pe.status_code == 422                                            # RUC peruano no es un RUT
    assert mal_rut.status_code == 422


def test_excel_plantilla_vista_previa_y_lote_sin_duplicar():
    from openpyxl import Workbook

    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            await _productos(c, h)
            plantilla = await c.get(f"{V}/compras/plantilla-excel", headers=h)
            vacia = (await c.post(f"{V}/compras/importar-excel", headers=h,
                                  files={"archivo": ("p.xlsx", plantilla.content)})).json()
            wb = Workbook()
            ws = wb.active
            ws.title = "Comprobantes"
            ws.append(["RUC proveedor", "Proveedor (nombre)", "Tipo de comprobante", "Serie", "Número",
                       "Fecha de emisión", "Moneda", "Tipo de cambio", "Condición", "Fecha de vencimiento", "Total"])
            ws.append(["20115190165", "DASUR", "Boleta de venta", "BO02", "001929", HOY.strftime("%d/%m/%Y"),
                       "PEN", None, "Crédito", (HOY + timedelta(days=7)).strftime("%d/%m/%Y"), 154.6])
            ws.append(["20115190165", "DASUR", "Cosa rara", "BO02", "2000", "31/02/2025", "PEN", None, "Crédito", None, 10])
            wd = wb.create_sheet("Detalle")
            wd.append(["RUC proveedor", "Serie", "Número", "Código del proveedor", "Descripción", "Presentación",
                       "Cantidad", "Unidades por presentación", "Precio unitario", "Subtotal"])
            for cod, d, pr, q, pu in DASUR:
                wd.append(["20115190165", "BO02", "1929", cod, d, pr, q, 1, pu, round(q * pu, 2)])
            wp = wb.create_sheet("Pagos")
            wp.append(["RUC proveedor", "Proveedor (nombre)", "Fecha del pago", "Monto", "Medio de pago",
                       "N° de operación", "Serie (comprobante que paga)", "Número (comprobante que paga)"])
            wp.append(["20115190165", "DASUR", HOY.strftime("%d/%m/%Y"), 50, "Yape", "123", "BO02", "1929"])
            buf = io.BytesIO()
            wb.save(buf)
            prev = (await c.post(f"{V}/compras/importar-excel", headers=h,
                                 files={"archivo": ("compras.xlsx", buf.getvalue())})).json()
            compras = [{k: v for k, v in b.items() if k in (
                "proveedor_id", "proveedor", "tipo_comprobante", "serie", "numero", "fecha_emision", "moneda",
                "condicion", "fecha_vencimiento", "total", "medio_pago", "origen", "lineas")} for b in prev["compras"]]
            lote = (await c.post(f"{V}/compras/lote", headers=h, json={"compras": compras, "pagos": prev["pagos"]})).json()
            otra_vez = (await c.post(f"{V}/compras/lote", headers=h, json={"compras": compras, "pagos": []})).json()
            cxp = (await c.get(f"{V}/compras/cuentas-por-pagar", headers=h)).json()
            return plantilla, vacia, prev, lote, otra_vez, cxp
    plantilla, vacia, prev, lote, otra_vez, cxp = asyncio.run(go())
    assert plantilla.status_code == 200 and plantilla.content[:2] == b"PK"
    assert vacia["compras"] == [] and vacia["errores"] == []                 # las filas de ejemplo se ignoran
    assert len(prev["compras"]) == 1 and len(prev["compras"][0]["lineas"]) == 6
    assert sum(1 for l in prev["compras"][0]["lineas"] if l["producto_id"]) == 4
    assert {e["fila"] for e in prev["errores"]} == {3} and prev["errores"][0]["hoja"] == "Comprobantes"
    assert len(prev["pagos"]) == 1 and prev["pagos"][0]["medio_pago"] == "YAPE"
    assert lote == {"creadas": 1, "pagos": 1, "omitidas": [], "errores": []}
    assert otra_vez["creadas"] == 0 and len(otra_vez["omitidas"]) == 1
    assert cxp["deuda_total"] == 104.6


XML_UBL = """<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
 <cbc:ID>F001-000123</cbc:ID><cbc:IssueDate>{fecha}</cbc:IssueDate><cbc:InvoiceTypeCode>01</cbc:InvoiceTypeCode>
 <cbc:DocumentCurrencyCode>PEN</cbc:DocumentCurrencyCode>
 <cac:AccountingSupplierParty><cac:Party><cac:PartyIdentification><cbc:ID schemeID="6">20115190165</cbc:ID></cac:PartyIdentification>
 <cac:PartyLegalEntity><cbc:RegistrationName>DISTRIBUIDORA ABARROTERA DEL SUR EIRL</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>
 <cac:TaxTotal><cbc:TaxAmount currencyID="PEN">10.80</cbc:TaxAmount></cac:TaxTotal>
 <cac:LegalMonetaryTotal><cbc:PayableAmount currencyID="PEN">70.80</cbc:PayableAmount></cac:LegalMonetaryTotal>
 <cac:InvoiceLine><cbc:ID>1</cbc:ID><cbc:InvoicedQuantity unitCode="NIU">24</cbc:InvoicedQuantity>
 <cbc:LineExtensionAmount currencyID="PEN">60.00</cbc:LineExtensionAmount>
 <cac:Item><cbc:Description>IDEAL CREMOSITA MZC LAC X 395 GR. PE</cbc:Description>
 <cac:SellersItemIdentification><cbc:ID>1842</cbc:ID></cac:SellersItemIdentification></cac:Item>
 <cac:Price><cbc:PriceAmount currencyID="PEN">2.50</cbc:PriceAmount></cac:Price></cac:InvoiceLine>
</Invoice>"""


def test_xml_gratis_foto_requiere_servicio_y_superadmin_lo_activa():
    async def go():
        async with await _cliente() as c:
            h, j = await _negocio(c)
            await _productos(c, h)
            xml = await c.post(f"{V}/compras/documentos/leer", headers=h,
                               files={"archivo": ("f.xml", XML_UBL.format(fecha=HOY).encode(), "text/xml")})
            foto = await c.post(f"{V}/compras/documentos/leer", headers=h,
                                files={"archivo": ("boleta.jpg", b"\xff\xd8\xff" + b"0" * 100, "image/jpeg")})
            antes = (await c.get(f"{V}/compras/documentos/servicio", headers=h)).json()
            # superadmin activa el servicio
            hd, dev = await _negocio(c)
            await _sql("update usuarios set es_superadmin=true where id=$1", uuid.UUID(dev["usuario_id"]))
            try:
                sin_cupo = await c.patch(f"{V}/suscripcion/admin/negocios/{j['negocio_id']}/lectura-documentos",
                                         headers=hd, json={"activa": True, "cupo": 0})
                ok = await c.patch(f"{V}/suscripcion/admin/negocios/{j['negocio_id']}/lectura-documentos",
                                   headers=hd, json={"activa": True, "cupo": 50})
                lista = (await c.get(f"{V}/suscripcion/admin/negocios", headers=hd)).json()["negocios"]
            finally:
                await _sql("update usuarios set es_superadmin=false where id=$1", uuid.UUID(dev["usuario_id"]))
            prohibido = await c.patch(f"{V}/suscripcion/admin/negocios/{j['negocio_id']}/lectura-documentos",
                                      headers=h, json={"activa": True, "cupo": 999})
            despues = (await c.get(f"{V}/compras/documentos/servicio", headers=h)).json()
            item = next(n for n in lista if n["negocio_id"] == j["negocio_id"])
            return xml, foto, antes, sin_cupo, ok, prohibido, despues, item
    xml, foto, antes, sin_cupo, ok, prohibido, despues, item = asyncio.run(go())
    assert xml.status_code == 200, xml.text
    b = xml.json()
    assert b["origen"] == "XML" and b["tipo_comprobante"] == "FACTURA" and b["serie"] == "F001" and b["numero"] == "123"
    assert b["proveedor"]["ruc"] == "20115190165" and b["total"] == 70.8 and b["impuesto"] == 10.8
    assert b["lineas"][0]["cantidad"] == 24 and b["lineas"][0]["costo_unitario"] == 2.5 and b["lineas"][0]["producto_id"]
    assert foto.status_code == 402 and "servicio adicional" in foto.json()["detail"]
    assert antes["activo"] is False and antes["xml_gratis"] is True
    assert sin_cupo.status_code == 422 and ok.status_code == 200
    assert prohibido.status_code == 403
    assert despues == {**despues, "activo": True, "cupo_mensual": 50, "usados_mes": 0, "disponibles": 50}
    assert item["lectura_documentos_activa"] is True and item["lectura_documentos_cupo"] == 50


def test_app_anterior_sigue_funcionando_y_aplica_pagos():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            pid = (await c.post(f"{V}/inventario/productos", headers=h, json={"nombre": "Azúcar", "precio_venta": 4})).json()["id"]
            p = (await c.post(f"{V}/proveedores", headers=h, json={"nombre": "Antiguo"})).json()
            compra = await c.post(f"{V}/proveedores/{p['id']}/movimientos", headers=h, json={
                "tipo": "COMPRA", "monto": 30, "descripcion": "azúcar",
                "detalles": [{"producto_id": pid, "cantidad_compra": 10, "costo_unitario_compra": 3}]})
            pago = await c.post(f"{V}/proveedores/{p['id']}/movimientos", headers=h, json={"tipo": "PAGO", "monto": 10})
            movs = (await c.get(f"{V}/proveedores/{p['id']}/movimientos", headers=h)).json()
            compras = (await c.get(f"{V}/compras?proveedor_id={p['id']}", headers=h)).json()
            borrar_pago = await c.delete(f"{V}/proveedores/{p['id']}/movimientos/{pago.json()['id']}", headers=h)
            prov = (await c.get(f"{V}/proveedores/{p['id']}", headers=h)).json()
            return compra, pago, movs, compras, borrar_pago, prov
    compra, pago, movs, compras, borrar_pago, prov = asyncio.run(go())
    assert compra.status_code == 201, compra.text and pago.status_code == 201
    assert compra.json()["condicion"] == "CREDITO" and compra.json()["detalles"][0]["cantidad_stock"] == 10
    assert len(movs) == 2
    assert compras[0]["pagado"] == 10 and compras[0]["estado"] == "PARCIAL" and compras[0]["fecha_vencimiento"] is None
    assert borrar_pago.status_code == 204 and prov["saldo"] == 30
