"""
[v2.1] AISLAMIENTO ENTRE NEGOCIOS (multi-tenant) contra un PostgreSQL REAL.

[APRENDE] CaseritoAI guarda a TODOS los negocios en las mismas tablas,
separados por la columna negocio_id. El error más grave posible en una app
así es que la Bodega A pueda ver o cambiar datos de la Bodega B solo con
cambiar un id en la URL (IDOR: Insecure Direct Object Reference).

La prueba: se siembra la Bodega B con una fila en CADA tabla, se toma una
"foto" de todos sus datos, y la Bodega A (admin, con sesión válida) ataca
todos los endpoints que reciben un id usando los ids de B. Luego:
  - ninguna respuesta puede ser 2xx (no debe filtrarse ni un dato),
  - la foto de B debe quedar IDÉNTICA (no se modificó ni borró nada).
"""
import asyncio
import os
import uuid

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL or os.environ.get("DATABASE_URL") != URL,
                                reason="requiere TEST_DATABASE_URL (y DATABASE_URL igual) con PostgreSQL real")

if URL and os.environ.get("DATABASE_URL") == URL:
    from tests.test_cuenta_v2 import _sql, _sembrar_todo, _cliente, _registrar, _email
    from app.services.cuenta_service import ORDEN_PURGA


def run(coro):
    return asyncio.run(coro)


async def _foto(negocio_id):
    """Todas las filas de B, tabla por tabla, para comparar antes/después."""
    foto = {}
    for tabla, cond in ORDEN_PURGA:
        filas = await _sql(f"select * from {tabla} where {cond.replace(':n', '$1')} order by 1", negocio_id, fetch=True)
        foto[tabla] = [dict(f) for f in filas]
    return foto


async def _ids_de(negocio_id):
    async def uno(q):
        r = await _sql(q, negocio_id, fetch=True)
        return str(r[0][0]) if r else str(uuid.uuid4())
    return {
        "cliente": await uno("select id from clientes where negocio_id=$1"),
        "mov_cliente": await uno("select id from movimientos_clientes where negocio_id=$1"),
        "proveedor": await uno("select id from proveedores where negocio_id=$1"),
        "mov_prov": await uno("select id from movimientos_proveedores where negocio_id=$1"),
        "producto": await uno("select id from productos where negocio_id=$1"),
        "categoria": await uno("select id from categorias where negocio_id=$1"),
        "venta": await uno("select id from ventas where negocio_id=$1"),
        "usuario": await uno("select id from usuarios where negocio_id=$1"),
        "sesion": await uno("select id from sesiones_usuario where negocio_id=$1"),
    }


def test_negocio_a_no_puede_leer_ni_modificar_datos_de_negocio_b():
    async def go():
        async with await _cliente() as c:
            a, b = await _registrar(c, _email()), await _registrar(c, _email())
            nb = uuid.UUID(b["negocio_id"])
            await _sembrar_todo(nb)
            ids = await _ids_de(nb)
            antes = await _foto(nb)
            h = {"Authorization": f"Bearer {a['access_token']}"}
            V = "/api/v1"

            ataques = [
                ("GET", f"{V}/clientes/{ids['cliente']}", None),
                ("GET", f"{V}/clientes/{ids['cliente']}/movimientos", None),
                ("GET", f"{V}/clientes/{ids['cliente']}/reporte-pdf", None),
                ("PATCH", f"{V}/clientes/{ids['cliente']}", {"nombre": "HACKEADO"}),
                ("POST", f"{V}/clientes/{ids['cliente']}/movimientos", {"tipo": "FIADO", "monto": 999}),
                ("DELETE", f"{V}/clientes/{ids['cliente']}/movimientos/{ids['mov_cliente']}", None),
                ("DELETE", f"{V}/clientes/{ids['cliente']}", None),
                ("GET", f"{V}/proveedores/{ids['proveedor']}", None),
                ("GET", f"{V}/proveedores/{ids['proveedor']}/movimientos", None),
                ("PATCH", f"{V}/proveedores/{ids['proveedor']}", {"nombre": "HACKEADO"}),
                ("POST", f"{V}/proveedores/{ids['proveedor']}/movimientos", {"tipo": "COMPRA", "monto": 999}),
                ("PATCH", f"{V}/proveedores/{ids['proveedor']}/movimientos/{ids['mov_prov']}", {"descripcion": "HACK"}),
                ("DELETE", f"{V}/proveedores/{ids['proveedor']}/movimientos/{ids['mov_prov']}", None),
                ("DELETE", f"{V}/proveedores/{ids['proveedor']}", None),
                ("GET", f"{V}/inventario/productos/{ids['producto']}", None),
                ("GET", f"{V}/inventario/productos/{ids['producto']}/kardex", None),
                ("PATCH", f"{V}/inventario/productos/{ids['producto']}", {"nombre": "HACKEADO"}),
                ("POST", f"{V}/inventario/productos/{ids['producto']}/ajuste", {"cantidad": -999}),
                ("DELETE", f"{V}/inventario/productos/{ids['producto']}", None),
                ("PATCH", f"{V}/inventario/categorias/{ids['categoria']}", {"nombre": "HACKEADO"}),
                ("GET", f"{V}/ventas/{ids['venta']}", None),
                ("DELETE", f"{V}/ventas/{ids['venta']}", None),
                ("PATCH", f"{V}/admin/usuarios/{ids['usuario']}/password", {"password_nuevo": "tomada123"}),
                ("DELETE", f"{V}/admin/usuarios/{ids['usuario']}", None),
                ("DELETE", f"{V}/admin/sesiones/{ids['sesion']}", None),
                # endpoints de superadmin: un admin normal no debe poder usarlos
                ("POST", f"{V}/suscripcion/admin/negocios/{nb}/confirmar-pago", {}),
                ("PATCH", f"{V}/suscripcion/admin/negocios/{nb}/openai-key", {"openai_api_key": "sk-x"}),
            ]
            # referencias cruzadas: crear cosas PROPIAS apuntando a objetos de B
            ataques += [
                ("POST", f"{V}/inventario/productos", {"nombre": "mio", "precio_venta": 1, "precio_compra": 1,
                                                        "categoria_id": ids["categoria"], "proveedor_id": ids["proveedor"]}),
                ("POST", f"{V}/ventas", {"tipo_pago": "CREDITO", "cliente_id": ids["cliente"],
                                          "detalles": [{"descripcion": "x", "cantidad": 1, "precio_unitario": 1}]}),
                ("POST", f"{V}/ventas", {"tipo_pago": "CONTADO", "metodo_pago": "EFECTIVO",
                                          "detalles": [{"producto_id": ids["producto"], "descripcion": "x",
                                                        "cantidad": 5, "precio_unitario": 1}]}),
            ]

            # objetos PROPIOS de A, para atacar referencias por el costado
            r = await c.post(f"{V}/clientes", headers=h, json={"nombre": "Cliente de A", "celular": "988000111"})
            assert r.status_code == 201, r.text
            cli_a = r.json()["id"]
            r = await c.post(f"{V}/inventario/productos", headers=h,
                             json={"nombre": "Producto de A", "precio_venta": 1, "precio_compra": 1})
            assert r.status_code == 201, r.text
            prod_a = r.json()["id"]
            ataques += [
                ("PATCH", f"{V}/inventario/productos/{prod_a}", {"categoria_id": ids["categoria"]}),
                ("PATCH", f"{V}/inventario/productos/{prod_a}", {"proveedor_id": ids["proveedor"]}),
                # fiado a un cliente propio, pero descontando stock de un producto de B
                ("POST", f"{V}/clientes/{cli_a}/movimientos", {"tipo": "FIADO", "monto": 5,
                                                                 "producto_id": ids["producto"], "cantidad": 3}),
            ]

            fugas = []
            for metodo, ruta, cuerpo in ataques:
                r = await c.request(metodo, ruta, headers=h, json=cuerpo)
                if 200 <= r.status_code < 300:
                    # Un historial con id ajeno que responde 200 y LISTA VACÍA no filtra
                    # nada (la consulta ya va filtrada por negocio): se acepta.
                    if metodo == "GET" and r.json() == []:
                        continue
                    # El fiado a un cliente PROPIO es válido; lo que se verifica es que
                    # no quede vinculado al producto de B ni toque su stock (ver abajo).
                    if metodo == "POST" and ruta.endswith(f"/clientes/{cli_a}/movimientos"):
                        assert r.json().get("producto_id") is None, "el fiado quedó vinculado a un producto de B"
                        continue
                    fugas.append(f"{metodo} {ruta.replace(V, '')} → {r.status_code}")
            despues = await _foto(nb)
            cambios = [t for t in antes if antes[t] != despues[t]]

            # las referencias cruzadas creadas con éxito (201) dejan datos de A apuntando a B
            cruzadas = await _sql("""
                select 'productos' t, count(*) n from productos p
                  join categorias c on c.id=p.categoria_id where p.negocio_id=$1 and c.negocio_id<>$1
                union all select 'productos.proveedor', count(*) from productos p
                  join proveedores pr on pr.id=p.proveedor_id where p.negocio_id=$1 and pr.negocio_id<>$1
                union all select 'ventas.cliente', count(*) from ventas v
                  join clientes cl on cl.id=v.cliente_id where v.negocio_id=$1 and cl.negocio_id<>$1
                union all select 'detalles_venta.producto', count(*) from detalles_venta d
                  join ventas v on v.id=d.venta_id join productos p on p.id=d.producto_id
                  where v.negocio_id=$1 and p.negocio_id<>$1""", uuid.UUID(a["negocio_id"]), fetch=True)
            refs = [f"{r['t']}: {r['n']}" for r in cruzadas if r["n"]]
            return fugas, cambios, refs

    fugas, cambios, refs = run(go())
    assert not cambios, f"¡Datos de B modificados por A! tablas: {cambios}"
    assert not refs, f"A creó registros que apuntan a objetos de B: {refs}"
    # Algunas rutas 'ajenas' pueden devolver 2xx sin filtrar nada (p.ej. lista vacía);
    # se reportan explícitamente para revisarlas una por una.
    assert not fugas, "Respuestas 2xx con ids de otro negocio:\n  " + "\n  ".join(fugas)
