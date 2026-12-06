"""
[v2.1] Prueba de infra/sql/limpiar_negocios_cliente.sql contra un PostgreSQL REAL.

Se siembran 3 negocios con una fila en CADA tabla: uno del superadmin y dos
clientes. Tras correr el script: los clientes quedan en cero en todas las
tablas y los datos del superadmin quedan IDÉNTICOS. También verifica que el
script borre exactamente las tablas de ORDEN_PURGA (si se agrega una tabla
nueva, este test obliga a regenerar el script).
"""
import asyncio
import os
import re
import uuid
from pathlib import Path

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL or os.environ.get("DATABASE_URL") != URL,
                                reason="requiere TEST_DATABASE_URL (y DATABASE_URL igual) con PostgreSQL real")

SQL = Path(__file__).resolve().parents[2] / "infra" / "sql" / "limpiar_negocios_cliente.sql"

if URL and os.environ.get("DATABASE_URL") == URL:
    import asyncpg
    from tests.test_cuenta_v2 import DSN, _sembrar_todo, _cliente, _registrar, _email, _contar, _sql
    from tests.test_aislamiento_v2 import _foto
    from app.services.cuenta_service import ORDEN_PURGA


def test_script_cubre_exactamente_orden_purga():
    tablas = re.findall(r"^delete from (\w+)", SQL.read_text(encoding="utf-8"), re.M)
    assert tablas == [t for t, _ in ORDEN_PURGA], "regenerar infra/sql/limpiar_negocios_cliente.sql"


def test_limpieza_borra_clientes_y_conserva_superadmin():
    async def go():
        async with await _cliente() as c:
            s, a, b = await _registrar(c, _email()), await _registrar(c, _email()), await _registrar(c, _email())
        ns, na, nb = (uuid.UUID(x["negocio_id"]) for x in (s, a, b))
        for n in (ns, na, nb):
            await _sembrar_todo(n)
        await _sql("update usuarios set es_superadmin = false")
        await _sql("update usuarios set es_superadmin = true where negocio_id = $1", ns)
        antes_s = await _foto(ns)

        conn = await asyncpg.connect(DSN.split("?")[0], host=DSN.split("host=")[1] if "host=" in DSN else None)
        try:
            await conn.execute(SQL.read_text(encoding="utf-8"))
        finally:
            await conn.close()

        assert await _foto(ns) == antes_s, "los datos del superadmin cambiaron"
        for n in (na, nb):
            restantes = {t: k for t, k in (await _contar(n)).items() if k}
            assert not restantes, f"quedaron filas del negocio cliente: {restantes}"
        assert (await _sql("select count(*) n from negocios", fetch=True))[0]["n"] >= 1
    asyncio.run(go())


def test_sin_superadmin_no_borra_nada():
    async def go():
        async with await _cliente() as c:
            await _registrar(c, _email())
        await _sql("update usuarios set es_superadmin = false")
        n_antes = (await _sql("select count(*) n from negocios", fetch=True))[0]["n"]
        conn = await asyncpg.connect(DSN.split("?")[0], host=DSN.split("host=")[1] if "host=" in DSN else None)
        try:
            with pytest.raises(asyncpg.RaiseError, match="no hay ningún superadmin"):
                await conn.execute(SQL.read_text(encoding="utf-8"))
        finally:
            await conn.close()
        assert (await _sql("select count(*) n from negocios", fetch=True))[0]["n"] == n_antes
    asyncio.run(go())
