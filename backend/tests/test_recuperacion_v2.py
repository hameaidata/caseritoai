"""
[v2.1] Tests de RECUPERACIÓN DE CONTRASEÑA contra un PostgreSQL REAL.

Flujo que se prueba (el mismo que hace la app en "¿Olvidaste tu contraseña?"):
  1. POST /auth/recuperar-password  {email}            -> se envía un código de 6 dígitos al correo
  2. POST /auth/confirmar-recuperacion {email, codigo, password_nuevo}
     -> cambia la contraseña, quema el código y cierra TODAS las sesiones.

[APRENDE] El correo no se envía de verdad: se reemplaza `enviar_codigo_recuperacion`
por una función que guarda el código en una lista (monkeypatch). Así el test ve
el código exacto que recibiría el usuario, sin tocar Gmail.

Correr en local: mismas instrucciones que tests/test_cuenta_v2.py.
"""
import asyncio
import os
import uuid

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL or os.environ.get("DATABASE_URL") != URL,
                                reason="requiere TEST_DATABASE_URL (y DATABASE_URL igual) con PostgreSQL real")

if URL and os.environ.get("DATABASE_URL") == URL:
    import asyncpg
    import httpx
    from app.main import app
    from app.api.v1.endpoints import auth as auth_endpoints

DSN = (URL or "").replace("postgresql+asyncpg://", "postgresql://")
API = "/api/v1/auth"
MSG_GENERICO = "Si el correo corresponde a un administrador activo"


def run(coro):
    return asyncio.run(coro)


async def _sql(q, *args, fetch=False):
    c = await asyncpg.connect(DSN.split("?")[0], host=DSN.split("host=")[1] if "host=" in DSN else None)
    try:
        return await (c.fetch(q, *args) if fetch else c.execute(q, *args))
    finally:
        await c.close()


@pytest.fixture
def buzon(monkeypatch):
    """Bandeja de entrada falsa: cada correo de recuperación se guarda aquí."""
    enviados = []

    async def falso_envio(to_email, nombre, codigo):
        enviados.append({"to": to_email, "codigo": codigo})

    monkeypatch.setattr(auth_endpoints, "enviar_codigo_recuperacion", falso_envio)
    return enviados


def _cliente():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


def _email():
    return f"r{uuid.uuid4().hex[:8]}@prueba.pe"


async def _registrar(c, email, pw="secreta123"):
    import random
    diez = "20" + "".join(random.choice("0123456789") for _ in range(8))
    dv = 11 - sum(int(d) * p for d, p in zip(diez, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11
    ruc = diez + str({10: 0, 11: 1}.get(dv, dv))
    r = await c.post(f"{API}/register", json={"negocio": {"nombre": f"Bodega {email}", "celular": "999", "ruc": ruc},
                                              "usuario": {"nombre": "Dueño", "email": email, "password": pw}})
    assert r.status_code == 201, r.text
    return r.json()


async def _login(c, email, pw):
    return await c.post(f"{API}/login", json={"email": email, "password": pw})


async def _pedir(c, email):
    r = await c.post(f"{API}/recuperar-password", json={"email": email})
    assert r.status_code == 200 and MSG_GENERICO in r.json()["message"], r.text
    return r


async def _confirmar(c, email, codigo, pw="nueva456"):
    return await c.post(f"{API}/confirmar-recuperacion",
                        json={"email": email, "codigo": codigo, "password_nuevo": pw})


def _codigo_incorrecto(bueno):
    return "000000" if bueno != "000000" else "111111"


# ── 1. Camino feliz completo ────────────────────────────────────────────────

def test_flujo_completo_cambia_password_y_cierra_sesiones(buzon):
    async def go():
        async with _cliente() as c:
            email = _email()
            reg = await _registrar(c, email)
            token_viejo = reg["access_token"]
            h = {"Authorization": f"Bearer {token_viejo}"}
            assert (await c.get(f"{API}/me", headers=h)).status_code == 200

            await _pedir(c, email)
            assert len(buzon) == 1 and buzon[0]["to"] == email
            codigo = buzon[0]["codigo"]
            assert len(codigo) == 6 and codigo.isdigit()

            # en la BD se guarda el HASH, nunca el código en claro
            filas = await _sql("select codigo_hash from tokens_recuperacion t join usuarios u on u.id=t.usuario_id "
                               "where u.email=$1", email, fetch=True)
            assert filas and all(f["codigo_hash"] != codigo and len(f["codigo_hash"]) == 64 for f in filas)

            r = await _confirmar(c, email, codigo)
            assert r.status_code == 200, r.text

            assert (await c.get(f"{API}/me", headers=h)).status_code == 401, "la sesión vieja debe quedar cerrada"
            assert (await _login(c, email, "secreta123")).status_code == 401, "la contraseña vieja ya no sirve"
            assert (await _login(c, email, "nueva456")).status_code == 200, "la nueva sí"

            # el código es de un solo uso
            assert (await _confirmar(c, email, codigo, "otra789")).status_code == 400
            assert (await _login(c, email, "nueva456")).status_code == 200
    run(go())


# ── 2. No revela si el correo existe (anti-enumeración) ─────────────────────

def test_correo_inexistente_o_empleado_responde_igual_y_no_envia(buzon):
    async def go():
        async with _cliente() as c:
            await _pedir(c, _email())                       # no existe
            empleado = _email()
            await _registrar(c, empleado)
            await _sql("update usuarios set es_admin=false where email=$1", empleado)
            await _pedir(c, empleado)                       # existe pero no es admin
            inactivo = _email()
            await _registrar(c, inactivo)
            await _sql("update usuarios set activo=false where email=$1", inactivo)
            await _pedir(c, inactivo)                       # admin desactivado
            assert buzon == [], "no debe enviarse ningún correo"
    run(go())


# ── 3. Validaciones del código ──────────────────────────────────────────────

def test_codigo_incorrecto_vencido_y_password_corta(buzon):
    async def go():
        async with _cliente() as c:
            email = _email()
            await _registrar(c, email)
            await _pedir(c, email)
            codigo = buzon[-1]["codigo"]

            assert (await _confirmar(c, email, codigo, "123")).status_code == 400          # < 6 caracteres
            assert (await _confirmar(c, email, _codigo_incorrecto(codigo))).status_code == 400
            assert (await _confirmar(c, _email(), codigo)).status_code == 400              # otro correo

            # vencido (simula que pasaron más de 15 minutos)
            await _sql("update tokens_recuperacion set expires_at=now()-interval '1 minute' "
                       "where usuario_id=(select id from usuarios where email=$1)", email)
            assert (await _confirmar(c, email, codigo)).status_code == 400
            assert (await _login(c, email, "secreta123")).status_code == 200, "la contraseña no cambió"
    run(go())


# ── 4. Seguridad: fuerza bruta y códigos viejos ─────────────────────────────

def test_fuerza_bruta_bloquea_el_codigo(buzon):
    """6 dígitos = 1.000.000 combinaciones. Sin límite de intentos, un atacante que
    conoce el correo puede probarlas todas en los 15 minutos de vigencia."""
    async def go():
        async with _cliente() as c:
            email = _email()
            await _registrar(c, email)
            await _pedir(c, email)
            bueno = buzon[-1]["codigo"]
            malos = [f"{i:06d}" for i in range(20) if f"{i:06d}" != bueno][:5]
            for m in malos:
                assert (await _confirmar(c, email, m)).status_code == 400
            r = await _confirmar(c, email, bueno)
            assert r.status_code == 400, "tras 5 intentos fallidos el código debe quedar invalidado"
            assert (await _login(c, email, "secreta123")).status_code == 200
    run(go())


def test_pedir_codigo_nuevo_invalida_el_anterior(buzon):
    async def go():
        async with _cliente() as c:
            email = _email()
            await _registrar(c, email)
            await _pedir(c, email)
            await _pedir(c, email)
            viejo, nuevo = buzon[0]["codigo"], buzon[1]["codigo"]
            if viejo != nuevo:
                assert (await _confirmar(c, email, viejo)).status_code == 400, "solo vale el último código enviado"
            assert (await _confirmar(c, email, nuevo)).status_code == 200
    run(go())


def test_limite_de_correos_por_usuario(buzon):
    """Evita usar el endpoint para inundar la bandeja de alguien (y gastar la cuota de Gmail)."""
    async def go():
        async with _cliente() as c:
            email = _email()
            await _registrar(c, email)
            for _ in range(6):
                await _pedir(c, email)           # siempre responde el mismo mensaje genérico
            assert len(buzon) == 3, f"máximo 3 correos cada 15 min, se enviaron {len(buzon)}"
    run(go())
