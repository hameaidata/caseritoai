"""
[v2.1] Diagnóstico de las claves de OpenAI (voz). NUNCA imprime una clave.

Uso (PowerShell, raíz del repo):   python infra/scripts/probar_openai.py
                                   python infra/scripts/probar_openai.py --voz   (prueba REAL de modelos)

[v2.1] --voz llama de verdad a cada modelo registrado (cuesta menos de 1 centavo):
transcribe 2 segundos de audio y pide un JSON, con EXACTAMENTE el mismo código
que usa la app (backend/app/services/voz_service.py). Úsalo antes de cambiar el
modelo en Sistema → IA: OpenAI apaga gpt-4o/gpt-4o-mini el 14-ene-2027 y
whisper-1 el 26-feb-2027.

[APRENDE] La app elige la clave en este orden (app/services/voz_service.py):
  1. Clave PROPIA del negocio   → configuracion_negocio.openai_api_key  (pantalla "Negocios y pagos")
  2. Clave GLOBAL del panel     → configuracion_sistema.openai_api_key  (pantalla "Configuración del sistema")
  3. Variable OPENAI_API_KEY    → infra/aws/caseritoai-lambda-env.json  (solo si 1 y 2 están vacías)
Si un negocio tiene clave propia VIEJA, seguirá fallando aunque cambies la global.
"""
import asyncio
import hashlib
import json
import urllib.error
import urllib.request
from pathlib import Path

ENV = Path(__file__).resolve().parents[1] / "aws" / "caseritoai-lambda-env.json"
v = json.loads(ENV.read_text(encoding="utf-8"))
v = v.get("Variables", v)


def huella(k):
    return hashlib.sha256(k.encode()).hexdigest()[:6]


MODELOS = ("whisper-1", "gpt-4o-mini", "gpt-transcribe")  # transcribir · interpretar · alternativa


def _estado(k, modelo):
    try:
        req = urllib.request.Request(f"https://api.openai.com/v1/models/{modelo}",
                                     headers={"Authorization": f"Bearer {k}"})
        urllib.request.urlopen(req, timeout=15)
        return "ok"
    except urllib.error.HTTPError as e:
        return str(e.code)
    except Exception as e:
        return type(e).__name__


def probar(k):
    """Estado de una clave contra cada modelo (consultar un modelo no gasta tokens).

    [APRENDE] 401 = clave inválida/revocada · 404 = la clave es válida pero su
    PROYECTO no tiene permiso para ese modelo (Projects → Limits → modelos
    permitidos) · 429 = sin saldo o límite. Un 404 en whisper-1 rompe la voz.
    """
    k = (k or "").strip()
    if not k:
        return "vacía"
    r = {m: _estado(k, m) for m in MODELOS}
    if all(v == "401" for v in r.values()):
        return f"✗ INVÁLIDA o revocada (huella {huella(k)})"
    det = "  ".join(f"{m}:{'✓' if v == 'ok' else '✗' + v}" for m, v in r.items())
    voz_ok = r["whisper-1"] == "ok" and r["gpt-4o-mini"] == "ok"
    return f"{'✓' if voz_ok else '✗'} clave válida (huella {huella(k)})  {det}"


async def main():
    import asyncpg
    print(f"3. Archivo JSON (OPENAI_API_KEY) ........ {probar(v.get('OPENAI_API_KEY'))}")
    url = v["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    c = await asyncpg.connect(url, timeout=20)
    try:
        glob = await c.fetchval("select openai_api_key from configuracion_sistema where id = 1")
        print(f"2. Global del panel (BD) ................ {probar(glob)}")
        filas = await c.fetch("""
            select n.nombre, cn.openai_api_key from configuracion_negocio cn
            join negocios n on n.id = cn.negocio_id
            where coalesce(cn.openai_api_key, '') <> '' order by n.nombre""")
        print(f"1. Negocios con clave PROPIA: {len(filas)}")
        for f in filas:
            print(f"     - {f['nombre'][:30]:<30} {probar(f['openai_api_key'])}")
    finally:
        await c.close()
    print("\nLa voz de un negocio usa: su clave propia si tiene; si no, la global del panel; si no, la del JSON.")


async def probar_voz():
    """Prueba REAL de cada modelo con el código de producción."""
    import base64 as b64
    import io
    import math
    import struct
    import sys
    import wave
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from openai import AsyncOpenAI
    from app.services.voz_service import ContextoIA, completar_json, transcribir_audio

    clave = (v.get("OPENAI_API_KEY") or "").strip()
    if not clave:
        print("Falta OPENAI_API_KEY en infra/aws/caseritoai-lambda-env.json")
        return
    wav = io.BytesIO()
    with wave.open(wav, "wb") as w:                     # 2 s de un tono suave (16 kHz mono)
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(2 * math.pi * 440 * i / 16000)))
                               for i in range(32000)))
    audio = b64.b64encode(wav.getvalue()).decode()
    cliente = AsyncOpenAI(api_key=clave)
    print(f"Clave del JSON (huella {huella(clave)})\n")
    for m in ("whisper-1", "gpt-transcribe", "gpt-4o-mini-transcribe"):
        ctx = ContextoIA(cliente, m, "gpt-4o-mini", False)
        try:
            await transcribir_audio(cliente, audio, m, ctx)
            print(f"  ✓ transcripción {m:<24} ({ctx.segundos_audio:.1f} s medidos)")
        except Exception as e:
            print(f"  ✗ transcripción {m:<24} {type(e).__name__}: {str(e)[:120]}")
    for m in ("gpt-4o-mini", "gpt-6-luna"):
        ctx = ContextoIA(cliente, "whisper-1", m, False)
        try:
            r = json.loads(await completar_json(ctx, [{"role": "user", "content":
                'Responde en JSON {"items":[{"descripcion":..., "monto":...}]} para: le fié arroz cinco soles'}], 200))
            ok = isinstance(r.get("items"), list) and r["items"]
            print(f"  {'✓' if ok else '✗'} interpretación {m:<23} tokens {ctx.tokens_entrada}+{ctx.tokens_salida}  {json.dumps(r, ensure_ascii=False)[:80]}")
        except Exception as e:
            print(f"  ✗ interpretación {m:<23} {type(e).__name__}: {str(e)[:120]}")
    print("\nSi un modelo sale ✓, puedes elegirlo en la app: Sistema → Planes e IA → Modelos en uso.")


if "--voz" in __import__("sys").argv:
    asyncio.run(probar_voz())
else:
    asyncio.run(main())
