"""
Tests de lógica pura que no requieren base de datos: hashing/JWT, resolución
de claves de Culqi, extracción de mensajes de error de Culqi, y validación
de schemas Pydantic (ventas, fiados, suscripción).

Correr con: cd backend && pytest tests/ -v
"""
import pytest
from datetime import timedelta
from uuid import uuid4

from app.core.security import get_password_hash, verify_password, create_access_token, decode_token


# ── Seguridad: hashing y JWT ────────────────────────────────────────────────

def test_password_hash_no_es_texto_plano():
    hashed = get_password_hash("miPassword123")
    assert hashed != "miPassword123"
    assert hashed.startswith("$2b$")  # formato bcrypt


def test_password_hash_verifica_correctamente():
    hashed = get_password_hash("miPassword123")
    assert verify_password("miPassword123", hashed) is True
    assert verify_password("passwordIncorrecto", hashed) is False


def test_password_hash_es_distinto_cada_vez():
    # bcrypt usa salt aleatorio — dos hashes del mismo password deben diferir
    h1 = get_password_hash("miPassword123")
    h2 = get_password_hash("miPassword123")
    assert h1 != h2
    assert verify_password("miPassword123", h1)
    assert verify_password("miPassword123", h2)


def test_jwt_crea_y_decodifica_correctamente():
    token = create_access_token({"sub": "usuario-123"})
    payload = decode_token(token)
    assert payload is not None
    assert payload["sub"] == "usuario-123"


def test_jwt_token_invalido_retorna_none():
    assert decode_token("esto.no.es.un.jwt.valido") is None


def test_jwt_token_expirado_retorna_none():
    token = create_access_token({"sub": "usuario-123"}, expires_delta=timedelta(seconds=-1))
    assert decode_token(token) is None


# ── Culqi: resolución de claves ─────────────────────────────────────────────

def test_resolver_claves_culqi_usa_bd_si_esta_configurada():
    from app.api.v1.endpoints.suscripcion import _resolver_claves_culqi

    class CfgFake:
        culqi_public_key = "pk_live_real123"
        culqi_secret_key = "sk_live_real456"

    pk, sk = _resolver_claves_culqi(CfgFake())
    assert pk == "pk_live_real123"
    assert sk == "sk_live_real456"


def test_resolver_claves_culqi_ignora_placeholder():
    from app.api.v1.endpoints.suscripcion import _resolver_claves_culqi
    from app.core.config import settings

    class CfgFake:
        culqi_public_key = "pk_test_..."  # placeholder de siembra, no una clave real
        culqi_secret_key = "sk_test_..."

    pk, sk = _resolver_claves_culqi(CfgFake())
    # Debe caer al .env, no usar el placeholder literal
    assert pk == settings.CULQI_PUBLIC_KEY
    assert sk == settings.CULQI_SECRET_KEY


def test_resolver_claves_culqi_sin_config_cae_a_env():
    from app.api.v1.endpoints.suscripcion import _resolver_claves_culqi
    from app.core.config import settings

    pk, sk = _resolver_claves_culqi(None)
    assert pk == settings.CULQI_PUBLIC_KEY
    assert sk == settings.CULQI_SECRET_KEY


# ── Culqi: extracción de mensaje de error ───────────────────────────────────

def test_extraer_mensaje_error_culqi_usa_user_message():
    import httpx
    from app.api.v1.endpoints.suscripcion import _extraer_mensaje_error_culqi

    resp = httpx.Response(402, json={"user_message": "Tarjeta rechazada por el banco", "merchant_message": "insufficient_funds"})
    assert _extraer_mensaje_error_culqi(resp) == "Tarjeta rechazada por el banco"


def test_extraer_mensaje_error_culqi_fallback_merchant_message():
    import httpx
    from app.api.v1.endpoints.suscripcion import _extraer_mensaje_error_culqi

    resp = httpx.Response(402, json={"merchant_message": "algo_tecnico"})
    assert _extraer_mensaje_error_culqi(resp) == "algo_tecnico"


def test_extraer_mensaje_error_culqi_body_no_json():
    import httpx
    from app.api.v1.endpoints.suscripcion import _extraer_mensaje_error_culqi

    resp = httpx.Response(502, text="<html>Bad Gateway</html>")
    msg = _extraer_mensaje_error_culqi(resp)
    assert "Intenta de nuevo" in msg  # mensaje genérico, no revienta parseando


# ── Pydantic: schemas de venta ───────────────────────────────────────────────

def test_venta_create_rechaza_cantidad_cero():
    from app.schemas.venta import DetalleVentaCreate
    with pytest.raises(Exception):
        DetalleVentaCreate(descripcion="Arroz", cantidad=0, precio_unitario=5.0)


def test_venta_create_rechaza_precio_negativo():
    from app.schemas.venta import DetalleVentaCreate
    with pytest.raises(Exception):
        DetalleVentaCreate(descripcion="Arroz", cantidad=1, precio_unitario=-5.0)


def test_venta_create_acepta_datos_validos():
    from app.schemas.venta import DetalleVentaCreate
    d = DetalleVentaCreate(descripcion="Arroz 2kg", cantidad=2, precio_unitario=5.5)
    assert d.cantidad == 2
    assert d.descuento == 0.0  # default


# ── Pydantic: schema de fiado con vínculo a producto ────────────────────────

def test_movimiento_create_fiado_sin_producto_es_valido():
    from app.schemas.cliente import MovimientoCreate
    m = MovimientoCreate(tipo="FIADO", monto=10.0)
    assert m.producto_id is None
    assert m.cantidad is None


def test_movimiento_create_fiado_con_producto_vinculado():
    from app.schemas.cliente import MovimientoCreate
    pid = uuid4()
    m = MovimientoCreate(tipo="FIADO", monto=10.0, producto_id=pid, cantidad=2.5)
    assert m.producto_id == pid
    assert m.cantidad == 2.5


def test_movimiento_create_rechaza_tipo_invalido():
    from app.schemas.cliente import MovimientoCreate
    with pytest.raises(Exception):
        MovimientoCreate(tipo="TIPO_QUE_NO_EXISTE", monto=10.0)


# ── Pydantic: schema de suscripción ──────────────────────────────────────────

def test_pagar_suscripcion_request_requiere_token():
    from app.schemas.suscripcion import PagarSuscripcionRequest
    with pytest.raises(Exception):
        PagarSuscripcionRequest(num_dispositivos=1)  # falta culqi_token


def test_pagar_suscripcion_request_default_1_dispositivo():
    from app.schemas.suscripcion import PagarSuscripcionRequest
    r = PagarSuscripcionRequest(culqi_token="tkn_test_123")
    assert r.num_dispositivos == 1
