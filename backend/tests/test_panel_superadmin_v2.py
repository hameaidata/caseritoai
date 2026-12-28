"""
[v2.2] Panel del superadmin (Negocios y pagos): contacto de quien pidió el servicio,
plan detallado, consumo de IA del mes (clave global o propia), minutos de uso de la
app y resumen general.
"""
import asyncio
import uuid

from tests.test_compras_v2 import CON_BD, V, _negocio, pytestmark  # noqa: F401

if CON_BD:
    from tests.test_cuenta_v2 import _cliente, _sql


def test_panel_muestra_contacto_plan_consumo_ia_y_uso():
    async def go():
        async with await _cliente() as c:
            h, j = await _negocio(c)
            neg = uuid.UUID(j["negocio_id"])
            pid = (await c.post(f"{V}/inventario/productos", headers=h, json={
                "nombre": "Arroz", "precio_venta": 5, "stock_actual": 10})).json()["id"]
            await c.post(f"{V}/ventas", headers=h, json={"tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO",
                         "detalles": [{"producto_id": pid, "descripcion": "Arroz", "cantidad": 2, "precio_unitario": 5}]})
            sol = await c.post(f"{V}/compras/documentos/solicitar", headers=h, json={"mensaje": "Quiero leer mis facturas en PDF"})
            await _sql("insert into consumo_ia (negocio_id, funcion, segundos_audio, tokens_entrada, tokens_salida, costo_usd, clave_propia) "
                       "values ($1, 'voz_venta', 90, 1200, 300, 0.0123, false)", neg)
            hd, dev = await _negocio(c)
            await _sql("update usuarios set es_superadmin=true where id=$1", uuid.UUID(dev["usuario_id"]))
            try:
                r = (await c.get(f"{V}/suscripcion/admin/negocios", headers=hd)).json()
            finally:
                await _sql("update usuarios set es_superadmin=false where id=$1", uuid.UUID(dev["usuario_id"]))
            actividad = await _sql("select minutos, peticiones from actividad_diaria where negocio_id=$1", neg, fetch=True)
            return sol, r, actividad, j
    sol, r, actividad, j = asyncio.run(go())
    assert sol.status_code == 200, sol.text
    n = next(x for x in r["negocios"] if x["negocio_id"] == j["negocio_id"])
    assert n["admin_email"] and "@" in n["admin_email"] and n["usuarios"] == 1
    assert n["lectura_documentos_solicitante"] == n["admin_email"]
    assert n["lectura_documentos_mensaje"] == "Quiero leer mis facturas en PDF"
    assert n["ia"]["minutos_voz"] == 1.5 and n["ia"]["tokens_entrada"] == 1200 and n["ia"]["tokens_salida"] == 300
    assert n["ia"]["costo_global_usd"] == 0.0123 and n["ia"]["llamadas"] == 1
    assert n["ia"]["tokens_total_entrada"] == 1200 and n["ia"]["tokens_total_salida"] == 300 and n["ia"]["costo_total_usd"] == 0.0123
    assert n["uso"]["ventas_mes"] == 1 and n["uso"]["ventas_mes_total"] == 10
    assert n["uso"]["minutos_30d"] >= 1 and n["uso"]["ultima_actividad"]
    assert n["uso"]["ultimo_login"]                     # el registro abre una sesión
    assert n["prueba"] is not None and "fin" in n["prueba"] and n["creado"]
    assert actividad and actividad[0]["minutos"] >= 1
    assert {"total", "prueba", "activos", "vencidos", "solicitudes", "ia_costo_mes_usd", "activos_7d"} <= set(r["resumen"])
    assert r["resumen"]["solicitudes"] >= 1


def test_costo_ia_con_precio_de_respaldo_si_el_modelo_no_tiene_precio():
    from app.services.voz_service import costo_estimado
    # 1 min de audio (0.006) + 1M tokens de entrada (0.15) + 1M de salida (0.60)
    assert float(costo_estimado(60, "whisper-1", 1_000_000, 1_000_000)) == 0.756
    assert float(costo_estimado(60, "gpt-4o-mini-transcribe", 0, 0)) == 0.003
    assert float(costo_estimado(0, None, 2000, 500, usd_in=1, usd_out=2)) == 0.003
