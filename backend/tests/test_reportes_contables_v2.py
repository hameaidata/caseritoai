"""
[v2.1] Reportes contables: un mes de operaciones REALES por la API (Postgres
real) y verificación de cada cifra y de los cuadres entre los 5 reportes.

Escenario (todo al costo de S/ 5 el producto A y S/ 3 el B):
  compra con factura   A 20 u × 5   = 100 + IGV 18 = 118   (proveedor con RUC)
  compra sin factura   B 10 u × 3   =  30                  (proveedor sin RUC)
  venta contado efect. A 3 × 10     =  30   costo 15  (A gravado)
  venta contado Yape   B 2 × 6      =  12   costo  6  (B exonerado: sin IGV)
  venta al crédito     A 2 × 10     =  20   costo 10  (cliente Ana)
  fiado directo        A 1, S/ 15   =  15   costo  5  (cliente Ana)
  pago de Ana                       =  10
  venta A 1 × 10 y luego ANULADA    → no suma; el kardex sale y vuelve
  merma A −1                        → ajuste −5
"""
import asyncio
import io
import os
import uuid
from datetime import datetime, timedelta

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL or os.environ.get("DATABASE_URL") != URL,
                                reason="requiere TEST_DATABASE_URL (y DATABASE_URL igual) con PostgreSQL real")

if URL and os.environ.get("DATABASE_URL") == URL:
    from app.db.base import AsyncSessionLocal
    from app.services import reportes_contables_datos as D
    from tests.test_cuenta_v2 import _sql, _cliente, _registrar, _email

V = "/api/v1"


async def _escenario():
    async with await _cliente() as c:
        r = await _registrar(c, _email())
        neg = uuid.UUID(r["negocio_id"])
        h = {"Authorization": f"Bearer {r['access_token']}"}
        await _sql("update suscripciones set estado='ACTIVA', fecha_vencimiento=current_date+30 where negocio_id=$1", neg)
        # [v2.1] El RUC ya viene del registro (único por negocio): solo se completan los demás datos.
        await _sql("update negocios set direccion='Av. Prueba 123', regimen_tributario='MYPE' where id=$1", neg)

        async def post(ruta, cuerpo, esperado=201):
            res = await c.post(V + ruta, headers=h, json=cuerpo)
            assert res.status_code == esperado, (ruta, res.text)
            return res.json() if res.content else None

        a = await post("/inventario/productos", {"nombre": "Producto A", "precio_venta": 10})
        b = await post("/inventario/productos", {"nombre": "Producto B", "precio_venta": 6, "afectacion_igv": "20"})
        pr1 = await post("/proveedores", {"nombre": "Distribuidora Uno SAC", "ruc": "20999999991"})
        pr2 = await post("/proveedores", {"nombre": "Mercado (sin RUC)"})
        await post(f"/proveedores/{pr1['id']}/movimientos", {
            "tipo": "COMPRA", "monto": 118, "tiene_igv": True, "subtotal_sin_igv": 100, "monto_igv": 18,
            "numero_comprobante": "F001-000123",
            "detalles": [{"producto_id": a["id"], "cantidad_compra": 20, "costo_unitario_compra": 5}]})
        await post(f"/proveedores/{pr2['id']}/movimientos", {
            "tipo": "COMPRA", "monto": 30,
            "detalles": [{"producto_id": b["id"], "cantidad_compra": 10, "costo_unitario_compra": 3}]})
        ana = await post("/clientes", {"nombre": "Ana Torres", "celular": "999111222"})

        def det(p, cant, precio):
            return [{"producto_id": p["id"], "descripcion": p["nombre"], "cantidad": cant, "precio_unitario": precio}]
        await post("/ventas", {"tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO", "detalles": det(a, 3, 10)})
        await post("/ventas", {"tipo_pago": "CONTADO", "metodo_pago": "YAPE", "detalles": det(b, 2, 6)})
        await post("/ventas", {"tipo_pago": "CREDITO", "cliente_id": ana["id"], "detalles": det(a, 2, 10)})
        await post(f"/clientes/{ana['id']}/movimientos", {"tipo": "FIADO", "monto": 15, "producto_id": a["id"], "cantidad": 1})
        await post(f"/clientes/{ana['id']}/movimientos", {"tipo": "PAGO", "monto": 10})
        anul = await post("/ventas", {"tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO", "detalles": det(a, 1, 10)})
        assert (await c.delete(f"{V}/ventas/{anul['id']}", headers=h)).status_code == 204
        await post(f"/inventario/productos/{a['id']}/ajuste", {"cantidad": -1, "descripcion": "merma"}, 200)
        return neg, h


async def _todos(neg, per):
    async with AsyncSessionLocal() as db:
        cab = await D.cabecera(neg, db)
        return {"cab": cab,
                "res": await D.estado_resultados(neg, per, db),
                "ven": await D.registro_ventas(neg, per, db, cab["desagrega_igv"]),
                "cxc": await D.cuentas_por_cobrar(neg, per, db),
                "inv": await D.inventario_valorizado(neg, per, db),
                "com": await D.registro_compras(neg, per, db)}


def _mes_actual():
    hoy = datetime.now(D.LIMA)
    return D.Periodo(hoy.year, hoy.month)


def test_cifras_y_cuadres_entre_los_cinco_reportes():
    async def go():
        neg, _ = await _escenario()
        return await _todos(neg, _mes_actual())
    t = asyncio.run(go())
    res, ven, cxc, inv, com = (t[k] for k in ("res", "ven", "cxc", "inv", "com"))
    a = res["actual"]

    # 1. Estado de resultados
    assert (a["contado"], a["credito"], a["total"]) == (42.0, 35.0, 77.0)
    assert a["costo"] == 36.0 and a["utilidad"] == 41.0
    assert a["por_medio"] == {"EFECTIVO": 30.0, "YAPE": 12.0}
    assert (a["anuladas_n"], a["anuladas_monto"]) == (1, 10.0)
    assert res["cobranzas"] == 10.0 and res["saldo_cxc"] == 25.0

    # 2. Registro de ventas: 3 ventas válidas + 1 anulada (en cero) + 1 fiado directo
    assert len(ven["filas"]) == 5 and ven["validas"] == 4
    assert ven["total"] == 77.0 and round(ven["base"] + ven["igv"], 2) == 77.0
    # IGV solo de lo gravado: 30, 20 y 15 (el producto B es exonerado)
    assert ven["igv"] == round(sum(round(x - x / 1.18, 2) for x in (30, 20, 15)), 2)
    anulada = [f for f in ven["filas"] if f["anulada"]][0]
    assert anulada["total"] == 0 and anulada["condicion"] == "Anulada"

    # 3. Cuentas por cobrar
    assert cxc["total"] == 25.0 and cxc["tramos"]["0-30"] == 25.0 and cxc["deudores"] == 1
    m = cxc["movimiento"]
    assert (m["inicial"], m["fiados"], m["cobranzas"], m["final"]) == (0.0, 35.0, 10.0, 25.0)

    # 4. Inventario: A 13 u × 5 + B 8 u × 3 = 89; conciliación exacta
    c = inv["conciliacion"]
    assert (c["inicial"], c["compras"], c["costo_ventas"], c["ajustes"], c["final"]) == (0.0, 130.0, 36.0, -5.0, 89.0)
    assert round(c["inicial"] + c["compras"] - c["costo_ventas"] + c["ajustes"], 2) == c["final"]
    assert round(sum(d["valor"] for d in inv["detalle"]), 2) == c["final"]

    # 5. Registro de compras
    assert (com["gravadas"], com["no_gravadas"], com["igv"], com["total"]) == (100.0, 30.0, 18.0, 148.0)
    assert com["credito_fiscal"] == 18.0 and com["por_pagar"] == 148.0
    assert {f["tipo"] for f in com["filas"]} == {"Factura", "Sin comprobante"}

    # Cuadres CRUZADOS entre reportes
    assert a["costo"] == c["costo_ventas"]                      # resultados ↔ inventario
    assert res["saldo_cxc"] == cxc["total"] == m["final"]       # resultados ↔ cuentas por cobrar
    assert a["credito"] == m["fiados"]                          # ventas al crédito ↔ fiados del mes
    assert com["base_total"] == com["ingresado_kardex"] == c["compras"]  # compras ↔ inventario


def test_regimen_nrus_no_desagrega_igv():
    async def go():
        neg, _ = await _escenario()
        await _sql("update negocios set regimen_tributario='NRUS' where id=$1", neg)
        return await _todos(neg, _mes_actual())
    t = asyncio.run(go())
    assert t["cab"]["desagrega_igv"] is False
    assert t["ven"]["igv"] == 0 and t["ven"]["base"] == t["ven"]["total"] == 77.0


def test_mes_en_hora_de_lima_y_reconstruccion_de_inventario():
    """Una venta a las 23:30 del último día del mes anterior (hora de Lima) es
    de ESE mes, aunque en UTC ya sea el mes siguiente. Y el inventario del mes
    anterior se reconstruye desde el kardex."""
    async def go():
        neg, _ = await _escenario()
        actual = _mes_actual()
        prev = actual.anterior()
        fin_prev = datetime.combine(prev.fin_mes, datetime.min.time(), D.LIMA) + timedelta(hours=23, minutes=30)
        # Todo lo de hoy pasa al último día del mes anterior a las 23:30 (Lima).
        for tabla in ("ventas", "movimientos_clientes", "movimientos_proveedores", "kardex"):
            await _sql(f"update {tabla} set created_at=$2 where negocio_id=$1", neg, fin_prev)
        return await _todos(neg, prev), await _todos(neg, actual)
    ant, act = asyncio.run(go())
    assert ant["res"]["actual"]["total"] == 77.0 and act["res"]["actual"]["total"] == 0
    assert ant["inv"]["conciliacion"]["final"] == 89.0 == act["inv"]["conciliacion"]["inicial"]
    assert act["inv"]["conciliacion"]["compras"] == 0


def test_endpoint_entrega_pdf_y_excel_de_cada_reporte():
    async def go():
        neg, h = await _escenario()
        hoy = datetime.now(D.LIMA)
        out = {}
        async with await _cliente() as c:
            for tipo in ("resultados", "ventas", "cobrar", "inventario", "compras"):
                for formato in ("pdf", "excel"):
                    r = await c.get(f"{V}/reportes/contables/{tipo}",
                                    params={"anio": hoy.year, "mes": hoy.month, "formato": formato}, headers=h)
                    out[(tipo, formato)] = r
            futuro = await c.get(f"{V}/reportes/contables/resultados",
                                 params={"anio": hoy.year + 1, "mes": 1}, headers=h)
        ruc = (await _sql("select ruc from negocios where id=$1", neg, fetch=True))[0]["ruc"]
        return out, futuro, ruc
    out, futuro, ruc = asyncio.run(go())
    from openpyxl import load_workbook
    from pypdf import PdfReader
    for (tipo, formato), r in out.items():
        assert r.status_code == 200, (tipo, formato, r.text[:200])
        assert "attachment" in r.headers["content-disposition"]
        if formato == "pdf":
            texto = "".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
            assert f"RUC {ruc}" in texto and "Página 1 de" in texto, tipo
        else:
            wb = load_workbook(io.BytesIO(r.content))
            assert f"RUC {ruc}" in wb.active["A2"].value
    assert futuro.status_code == 400


def test_datos_fiscales_validan_ruc_y_regimen():
    async def go():
        async with await _cliente() as c:
            r = await _registrar(c, _email())
            # plan vigente: otras pruebas de la suite dejan la prueba gratuita en 0 días
            await _sql("update suscripciones set estado='ACTIVA', fecha_vencimiento=current_date+30 where negocio_id=$1",
                       uuid.UUID(r["negocio_id"]))
            h = {"Authorization": f"Bearer {r['access_token']}"}
            malo = await c.patch(f"{V}/negocio/datos-fiscales", headers=h, json={"ruc": "123"})
            malo2 = await c.patch(f"{V}/negocio/datos-fiscales", headers=h, json={"regimen_tributario": "OTRO"})
            ok = await c.patch(f"{V}/negocio/datos-fiscales", headers=h,
                               json={"ruc": "20601234565", "direccion": " Av. Lima 1 ", "regimen_tributario": "nrus"})
            leido = await c.get(f"{V}/negocio/datos-fiscales", headers=h)
            await _sql("update usuarios set es_admin=false where negocio_id=$1", uuid.UUID(r["negocio_id"]))
            empleado = await c.patch(f"{V}/negocio/datos-fiscales", headers=h, json={"direccion": "x"})
        return malo, malo2, ok, leido, empleado
    malo, malo2, ok, leido, empleado = asyncio.run(go())
    assert malo.status_code == 422 and malo2.status_code == 422
    assert ok.status_code == 200 and leido.json() == {"ruc": "20601234565", "direccion": "Av. Lima 1",
                                                      "regimen_tributario": "NRUS",
                                                      "tipo_contribuyente": "Persona jurídica",
                                                      "pais": "PE", "etiqueta_id": "RUC"}
    assert empleado.status_code == 403
