"""
[v2.2] Carga de productos por Excel: un código que ya existe suma stock al mismo producto
(no crea otro) y el administrador elige qué nombre conservar. Excel convierte "00001" en 1.
"""
import asyncio
import io
import json
import os

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
CON_BD = bool(URL) and os.environ.get("DATABASE_URL") == URL
if CON_BD:
    from tests.test_cuenta_v2 import _cliente
    from tests.test_compras_v2 import _negocio
pytestmark = pytest.mark.skipif(not CON_BD, reason="requiere TEST_DATABASE_URL con PostgreSQL real")
V = "/api/v1"


def _excel(filas):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Código", "Nombre", "Descripción", "Categoría", "Unidad venta", "Unidad compra", "Factor",
               "Precio venta", "Costo", "Stock", "Stock mínimo", "Vencimiento", "Días alerta", "IGV"])
    for f in filas:
        ws.append(f)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _fila(codigo, nombre, stock, costo=4, precio=5):
    return [codigo, nombre, None, None, "UND", "UND", 1, precio, costo, stock, 0, None, 30, "GRAVADO"]


async def _subir(c, h, contenido, vista_previa=False, decisiones=None):
    data = {"decisiones": json.dumps(decisiones)} if decisiones else None
    return await c.post(f"{V}/inventario/productos/importar-excel", headers=h,
                        params={"vista_previa": str(vista_previa).lower()}, data=data,
                        files={"archivo": ("productos.xlsx", contenido,
                                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


async def _productos(c, h):
    return [p for p in (await c.get(f"{V}/inventario/productos", headers=h)).json()]


def test_mismo_codigo_suma_stock_y_elige_nombre():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            primera = await _subir(c, h, _excel([_fila("00001", "Arroz Costeño Graneadito 1kg", 39)]))
            prod = (await _productos(c, h))[0]
            await c.post(f"{V}/inventario/productos/{prod['id']}/ajuste", headers=h,
                         json={"cantidad": -29, "descripcion": "ventas"})
            # Excel convierte 00001 en 1; el nombre viene más corto
            segunda = _excel([_fila(1, "Arroz Costeño 1kg", 20, costo=6)])
            previa = await _subir(c, h, segunda, vista_previa=True)
            sin_cambios = await _productos(c, h)
            final = await _subir(c, h, segunda, decisiones={"1": "nuevo"})
            return primera, previa, sin_cambios, final, await _productos(c, h)
    primera, previa, sin_cambios, final, prods = asyncio.run(go())
    assert primera.json()["creados"] == 1
    p = previa.json()
    assert p["nuevos"] == 0 and len(p["existentes"]) == 1
    e = p["existentes"][0]
    assert e["conflicto_nombre"] and e["nombre_actual"] == "Arroz Costeño Graneadito 1kg"
    assert e["nombre_excel"] == "Arroz Costeño 1kg" and e["stock_a_sumar"] == 20
    assert len(sin_cambios) == 1                                   # la vista previa no guarda
    assert final.json()["creados"] == 0 and final.json()["actualizados"] == 1
    assert len(prods) == 1                                         # no se duplicó
    assert prods[0]["nombre"] == "Arroz Costeño 1kg" and float(prods[0]["stock_actual"]) == e["stock_actual"] + 20
    assert prods[0]["codigo"] == "00001"                           # conserva el código original


def test_por_defecto_conserva_el_nombre_actual_y_junta_filas_repetidas():
    async def go():
        async with await _cliente() as c:
            h, _ = await _negocio(c)
            await _subir(c, h, _excel([_fila("A-10", "Leche Gloria Azul 400g", 5)]))
            r = await _subir(c, h, _excel([_fila("a-10", "Leche Gloria", 3), _fila("A-10 ", "Leche", 2),
                                           _fila("B-1", "Pan", 10), _fila("X", "Malo", -4)]))
            crear_dup = await c.post(f"{V}/inventario/productos", headers=h, json={
                "codigo": "A-10", "nombre": "Otra leche", "precio_venta": 4})
            return r, crear_dup, await _productos(c, h)
    r, crear_dup, prods = asyncio.run(go())
    d = r.json()
    assert d["creados"] == 1 and d["actualizados"] == 1 and any("negativo" in x for x in d["errores"])
    leche = next(p for p in prods if p["codigo"] == "A-10")
    assert leche["nombre"] == "Leche Gloria Azul 400g" and float(leche["stock_actual"]) == 10
    assert crear_dup.status_code == 409 and "Leche Gloria Azul 400g" in crear_dup.json()["detail"]
