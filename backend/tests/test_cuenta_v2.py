"""
[v2] Tests de eliminación de cuenta (política de Google Play) contra un
PostgreSQL REAL con el esquema de las migraciones.

Se saltan si no hay TEST_DATABASE_URL. Para correrlos en local:
    pip install pgserver
    python -c "import pgserver;s=pgserver.get_server('/tmp/pgdata',cleanup_mode=None);s.psql('create database caseritoai;')"
    export TEST_DATABASE_URL='postgresql+asyncpg://postgres@/caseritoai?host=/tmp/pgdata'
    DATABASE_URL=$TEST_DATABASE_URL alembic upgrade head
    DATABASE_URL=$TEST_DATABASE_URL AWS_LAMBDA_FUNCTION_NAME=test CRON_SECRET=x*30 python -m pytest tests/test_cuenta_v2.py

[APRENDE] El "sembrador" genérico llena TODAS las tablas de un negocio
leyendo el esquema (columnas obligatorias, llaves foráneas, enums), así la
prueba de purga no depende de recordar cada tabla a mano: si mañana se agrega
una tabla nueva con negocio_id y no se suma a ORDEN_PURGA, el test falla.
"""
import asyncio
import os
import uuid
from datetime import date, datetime, timezone

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL or os.environ.get("DATABASE_URL") != URL,
                                reason="requiere TEST_DATABASE_URL (y DATABASE_URL igual) con PostgreSQL real")

if URL and os.environ.get("DATABASE_URL") == URL:
    import asyncpg
    import httpx
    from app.main import app
    from app.services.cuenta_service import ORDEN_PURGA
    from app.core.security import get_password_hash

DSN = (URL or "").replace("postgresql+asyncpg://", "postgresql://")


def run(coro):
    return asyncio.run(coro)


async def _sql(q, *args, fetch=False):
    c = await asyncpg.connect(DSN.split("?")[0], host=DSN.split("host=")[1] if "host=" in DSN else None)
    try:
        return await (c.fetch(q, *args) if fetch else c.execute(q, *args))
    finally:
        await c.close()


async def _sembrar_todo(negocio_id: uuid.UUID) -> None:
    """Inserta 1 fila en cada tabla que depende del negocio, respetando FKs."""
    cols = await _sql("""
        select c.table_name, c.column_name, c.data_type, c.udt_name, c.is_nullable, c.column_default
        from information_schema.columns c where c.table_schema='public'""", fetch=True)
    fks = await _sql("""
        select tc.table_name t, kcu.column_name col, ccu.table_name ref
        from information_schema.table_constraints tc
        join information_schema.key_column_usage kcu on tc.constraint_name=kcu.constraint_name
        join information_schema.constraint_column_usage ccu on tc.constraint_name=ccu.constraint_name
        where tc.constraint_type='FOREIGN KEY'""", fetch=True)
    enums = {r["typname"]: r["l"] for r in await _sql(
        "select t.typname, min(e.enumlabel) l from pg_type t join pg_enum e on e.enumtypid=t.oid group by 1", fetch=True)}
    fk = {(r["t"], r["col"]): r["ref"] for r in fks}
    ids = {"negocios": negocio_id}
    ids["usuarios"] = (await _sql("select id from usuarios where negocio_id=$1 limit 1", negocio_id, fetch=True))[0]["id"]
    ids["suscripciones"] = (await _sql("select id from suscripciones where negocio_id=$1", negocio_id, fetch=True))[0]["id"]
    existentes = {"negocios", "usuarios", "suscripciones", "configuracion_negocio", "sesiones_usuario"}
    for tabla, _ in reversed(ORDEN_PURGA):
        if tabla in existentes:
            continue
        valores = {}
        for c in [c for c in cols if c["table_name"] == tabla]:
            n, dt, udt = c["column_name"], c["data_type"], c["udt_name"]
            if n == "negocio_id" and (tabla, n) not in fk:     # [v2.2] tablas sin FK (p. ej. actividad_diaria)
                valores[n] = negocio_id
                continue
            if (tabla, n) in fk:
                valores[n] = ids.get(fk[(tabla, n)]) if fk[(tabla, n)] in ids else None
                if valores[n] is None and c["is_nullable"] == "NO":
                    raise AssertionError(f"orden de siembra: {tabla}.{n} necesita {fk[(tabla, n)]}")
                continue
            if c["is_nullable"] == "YES" or c["column_default"] is not None:
                if n != "id":
                    continue
            valores[n] = (uuid.uuid4() if udt == "uuid" else 1 if dt in ("integer", "smallint", "bigint", "numeric", "double precision", "real")
                          else False if dt == "boolean" else date.today() if dt == "date"
                          else datetime.now(timezone.utc) if "timestamp" in dt else enums.get(udt, "x") if dt == "USER-DEFINED"
                          else uuid.uuid4().hex if n.endswith("_hash") else "x")   # [v2.3] hash único (enlaces_pago)
        ks = list(valores)
        casts = ["$%d::%s" % (i + 1, next(c for c in cols if c["table_name"] == tabla and c["column_name"] == k)["udt_name"]) for i, k in enumerate(ks)]
        fila = await _sql(f"insert into {tabla} ({','.join(ks)}) values ({','.join(casts)}) returning *", *[valores[k] for k in ks], fetch=True)
        if "id" in fila[0].keys():
            ids[tabla] = fila[0]["id"]


async def _contar(negocio_id):
    tot = {}
    for tabla, cond in ORDEN_PURGA:
        q = cond.replace(":n", "$1")
        tot[tabla] = (await _sql(f"select count(*) n from {tabla} where {q}", negocio_id, fetch=True))[0]["n"]
    return tot


async def _cliente():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


def _ruc(prefijo="20"):
    """RUC peruano válido (dígito de control correcto) y casi seguro único."""
    import random
    diez = prefijo + "".join(random.choice("0123456789") for _ in range(8))
    r = 11 - sum(int(d) * p for d, p in zip(diez, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11
    return diez + str({10: 0, 11: 1}.get(r, r))


async def _registrar(c, email, ruc=None):
    r = await c.post("/api/v1/auth/register", json={"negocio": {"nombre": f"Bodega {email}", "celular": "999",
                                                                "ruc": ruc or _ruc()},
                                                    "usuario": {"nombre": "Dueño", "email": email, "password": "secreta123"}})
    assert r.status_code == 201, r.text
    return r.json()


async def _login(c, email, pw="secreta123"):
    return await c.post("/api/v1/auth/login", json={"email": email, "password": pw})


def _email():
    return f"t{uuid.uuid4().hex[:8]}@prueba.pe"


# ── Cobertura del orden de purga ────────────────────────────────────────────

def test_orden_purga_cubre_todas_las_tablas_del_negocio():
    async def go():
        filas = await _sql("""select distinct table_name t from information_schema.columns
                               where table_schema='public' and column_name='negocio_id'""", fetch=True)
        return {r["t"] for r in filas}
    con_negocio = run(go())
    en_orden = {t for t, _ in ORDEN_PURGA}
    from app.services.cuenta_service import CONSERVAR_ANONIMIZADO
    faltan = con_negocio - en_orden - set(CONSERVAR_ANONIMIZADO)
    assert not faltan, f"tablas con negocio_id fuera de ORDEN_PURGA: {faltan}"
    assert "pagos_suscripcion" in en_orden and "negocios" in en_orden


# ── Flujo completo del dueño ────────────────────────────────────────────────

def test_dueno_programa_cancela_y_purga_sin_tocar_otro_negocio():
    async def go():
        async with await _cliente() as c:
            ea, eb = _email(), _email()
            a, b = await _registrar(c, ea), await _registrar(c, eb)
            na, nb = uuid.UUID(a["negocio_id"]), uuid.UUID(b["negocio_id"])
            await _sembrar_todo(na); await _sembrar_todo(nb)
            antes_a, antes_b = await _contar(na), await _contar(nb)
            assert all(v >= 1 for v in antes_a.values()), antes_a  # cada tabla tiene datos

            tok = (await _login(c, ea)).json()["access_token"]
            h = {"Authorization": f"Bearer {tok}"}
            assert (await c.post("/api/v1/cuenta/eliminar", headers=h, json={"password": "mala", "confirmacion": "ELIMINAR"})).status_code == 401
            assert (await c.post("/api/v1/cuenta/eliminar", headers=h, json={"password": "secreta123", "confirmacion": "si"})).status_code == 400
            r = await c.post("/api/v1/cuenta/eliminar", headers=h, json={"password": "secreta123", "confirmacion": "eliminar"})
            assert r.status_code == 200 and r.json()["alcance"] == "negocio" and r.json()["dias_gracia"] == 30

            assert (await c.get("/api/v1/auth/me", headers=h)).status_code == 401           # sesión revocada al instante
            r = await _login(c, ea)
            assert r.status_code == 403 and "se eliminará" in r.json()["detail"]           # aviso claro, no "credenciales"

            assert (await c.post("/api/v1/cuenta/cancelar-eliminacion", json={"email": ea, "password": "mala"})).status_code == 401
            assert (await c.post("/api/v1/cuenta/cancelar-eliminacion", json={"email": ea, "password": "secreta123"})).status_code == 200
            assert (await _login(c, ea)).status_code == 200                                 # recuperó la cuenta

            tok = (await _login(c, ea)).json()["access_token"]
            await c.post("/api/v1/cuenta/eliminar", headers={"Authorization": f"Bearer {tok}"},
                         json={"password": "secreta123", "confirmacion": "ELIMINAR"})
            await _sql("update negocios set eliminacion_programada_para = now() - interval '1 day' where id=$1", na)
            r = await c.post("/api/v1/cron/revisar-suscripciones", headers={"X-Cron-Secret": os.environ["CRON_SECRET"]})
            assert r.status_code == 200 and r.json()["negocios_eliminados"] >= 1

            despues_a, despues_b = await _contar(na), await _contar(nb)
            assert all(v == 0 for v in despues_a.values()), despues_a                       # NADA del negocio A
            assert despues_b == antes_b                                                     # B intacto
            assert (await c.post("/api/v1/cuenta/cancelar-eliminacion", json={"email": ea, "password": "secreta123"})).status_code == 401
    run(go())


# ── Empleado y superadmin ───────────────────────────────────────────────────

def test_empleado_se_elimina_solo_y_el_negocio_sigue():
    async def go():
        async with await _cliente() as c:
            ed = _email(); d = await _registrar(c, ed); nd = uuid.UUID(d["negocio_id"])
            ee = _email()
            await _sql("insert into usuarios (id, negocio_id, nombre, email, hashed_password, es_admin, es_superadmin, activo, created_at) "
                       "values ($1,$2,'Cajera',$3,$4,false,false,true,now())", uuid.uuid4(), nd, ee, get_password_hash("clave123"))
            r = await c.post("/api/v1/cuenta/eliminar-web", json={"email": ee, "password": "clave123", "confirmacion": "ELIMINAR"})
            assert r.status_code == 200 and r.json()["alcance"] == "usuario"
            fila = (await _sql("select nombre, email, activo from usuarios where negocio_id=$1 and es_admin=false", nd, fetch=True))[0]
            assert fila["activo"] is False and fila["email"].endswith("@eliminado.invalid") and fila["nombre"] == "Usuario eliminado"
            assert (await _login(c, ee, "clave123")).status_code == 401
            assert (await _login(c, ed)).status_code == 200                                 # el dueño sigue operando
    run(go())


def test_superadmin_no_se_elimina_desde_la_app():
    async def go():
        async with await _cliente() as c:
            es = _email(); s = await _registrar(c, es)
            await _sql("update usuarios set es_superadmin=true where email=$1", es)
            r = await c.post("/api/v1/cuenta/eliminar-web", json={"email": es, "password": "secreta123", "confirmacion": "ELIMINAR"})
            assert r.status_code == 400 and "superadministrador" in r.json()["detail"]
    run(go())
