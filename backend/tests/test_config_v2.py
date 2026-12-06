"""
[v2] Tests de la validación de configuración de producción
(app/core/config.py → Settings._validar_produccion).

Garantizan que el backend NUNCA arranque en producción con una SECRET_KEY
aleatoria (causa de sesiones invalidadas en cada cold start de Lambda y de
WebSocket rechazado con 401 entre caseritoai-api y caseritoai-ws).
"""
import pytest
from pydantic import ValidationError

from app.core.config import Settings


def _settings(**kwargs):
    # _env_file=None: el test no debe depender del backend/.env local
    return Settings(_env_file=None, **kwargs)


def test_produccion_sin_secret_key_falla():
    with pytest.raises(ValidationError, match="SECRET_KEY es obligatoria"):
        _settings(DEBUG=False, SECRET_KEY="")


def test_produccion_con_secret_key_corta_falla():
    with pytest.raises(ValidationError, match="al menos 32"):
        _settings(DEBUG=False, SECRET_KEY="corta")


def test_produccion_con_secret_key_valida_arranca():
    s = _settings(DEBUG=False, SECRET_KEY="x" * 40)
    assert s.SECRET_KEY == "x" * 40


def test_desarrollo_sin_secret_key_genera_una_temporal():
    s = _settings(DEBUG=True, SECRET_KEY="")
    assert len(s.SECRET_KEY) >= 32


def test_variables_desconocidas_se_ignoran():
    # Variables viejas que ya no existen en Settings no deben romper el arranque
    s = _settings(DEBUG=True, VARIABLE_QUE_YA_NO_EXISTE="x")
    assert not hasattr(s, "VARIABLE_QUE_YA_NO_EXISTE")


def test_redis_vacio_por_defecto_modo_solo_postgres():
    s = _settings(DEBUG=True)
    assert s.REDIS_URL == "" and s.VALIDAR_SESIONES is True


def test_version_v2():
    assert _settings(DEBUG=True).APP_VERSION.startswith("2.")
