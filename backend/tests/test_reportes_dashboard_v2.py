"""
[v2.2] La pestaña Reportes carga sus 4 dashboards en todos los períodos, también el
PDF/Excel. Regresión: "Resultados" fallaba con GroupingError (date_trunc con parámetro).
Los días se cuentan en hora de Lima (una venta de las 9 p. m. es de "hoy").
"""
import asyncio
import uuid

from tests.test_compras_v2 import CON_BD, HOY, V, _negocio, pytestmark  # noqa: F401

if CON_BD:
    from tests.test_cuenta_v2 import _cliente, _sql


def test_los_cuatro_dashboards_cargan_y_cuentan_en_hora_de_lima():
    async def go():
        async with await _cliente() as c:
            h, j = await _negocio(c)
            pid = (await c.post(f"{V}/inventario/productos", headers=h, json={
                "nombre": "Arroz", "precio_venta": 5, "stock_actual": 50, "costo_promedio": 3})).json()["id"]
            venta = await c.post(f"{V}/ventas", headers=h, json={
                "tipo_pago": "CONTADO", "detalles": [{"producto_id": pid, "descripcion": "Arroz", "cantidad": 2, "precio_unitario": 5}],
                "pagos": [{"metodo": "EFECTIVO", "monto": 4}, {"metodo": "YAPE", "monto": 6}]})
            # La venta fue hoy a las 9 p. m. de Lima (en UTC ya es mañana a las 2 a. m.)
            await _sql("update ventas set created_at = ($1::date + time '21:00') at time zone 'America/Lima' where id = $2",
                       HOY, uuid.UUID(venta.json()["id"]))
            cl = (await c.post(f"{V}/clientes", headers=h, json={"nombre": "Ana", "celular": "988000111"})).json()
            await c.post(f"{V}/clientes/{cl['id']}/movimientos", headers=h, json={"tipo": "FIADO", "monto": 20, "descripcion": "x"})
            await c.post(f"{V}/clientes/{cl['id']}/cobro", headers=h, json={"pagos": [{"metodo": "YAPE", "monto": 5}]})
            res = {}
            for t in ("resumen", "fiados", "inventario", "resultados"):
                for per in ("hoy", "semana", "mes"):
                    r = await c.get(f"{V}/reportes/dashboard/{t}", headers=h, params={"periodo": per, "formato": "json"})
                    res[(t, per)] = (r.status_code, r.json() if r.status_code == 200 else r.text)
            archivos = []
            for formato in ("pdf", "excel"):
                r = await c.get(f"{V}/reportes/dashboard/resultados", headers=h, params={"periodo": "mes", "formato": formato})
                archivos.append((r.status_code, r.content[:4]))
            return venta, res, archivos
    venta, res, archivos = asyncio.run(go())
    assert venta.status_code == 201, venta.text
    fallan = {k: v[1] for k, v in res.items() if v[0] != 200}
    assert not fallan, fallan
    assert res[("resumen", "hoy")][1]["venta_total"] == 30          # venta de las 9 p. m. de Lima (10) + fiado (20): cuentan hoy
    assert archivos[0] == (200, b"%PDF") and archivos[1][0] == 200 and archivos[1][1][:2] == b"PK"
