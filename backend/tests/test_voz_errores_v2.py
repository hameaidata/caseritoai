"""[v2.1] Los errores de OpenAI se traducen a mensajes claros para el bodeguero."""
import httpx
import openai

from app.services.voz_service import error_voz_http


def _resp(code):
    return httpx.Response(code, request=httpx.Request("POST", "https://api.openai.com/v1/audio/transcriptions"))


def test_sin_saldo_es_503_con_mensaje_claro():
    e = openai.RateLimitError("You exceeded your current quota", response=_resp(429),
                              body={"error": {"code": "insufficient_quota"}})
    # el código viene en el cuerpo; el SDK lo incluye en str(e)
    e = openai.RateLimitError("Error code: 429 - {'error': {'code': 'insufficient_quota'}}", response=_resp(429), body=None)
    h = error_voz_http(e)
    assert h.status_code == 503 and "no tiene saldo" in h.detail


def test_limite_por_minuto_es_429_reintentable():
    e = openai.RateLimitError("Rate limit reached for whisper-1", response=_resp(429), body=None)
    h = error_voz_http(e)
    assert h.status_code == 429 and "unos segundos" in h.detail


def test_clave_invalida_es_503():
    e = openai.AuthenticationError("Incorrect API key provided", response=_resp(401), body=None)
    assert error_voz_http(e).status_code == 503


def test_error_desconocido_no_filtra_detalle_tecnico():
    h = error_voz_http(RuntimeError("stacktrace interno con datos"))
    assert h.status_code == 500 and "stacktrace" not in h.detail
