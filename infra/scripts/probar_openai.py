"""
[v2.1] Diagnóstico de las claves de OpenAI (voz). NUNCA imprime una clave.

Uso (PowerShell, raíz del repo):   python infra/scripts/probar_openai.py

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


def probar(k):
    """Devuelve el estado de una clave consultando un modelo (no gasta tokens)."""
    k = (k or "").strip()
    if not k:
        return "vacía"
    try:
        req = urllib.request.Request("https://api.openai.com/v1/models/whisper-1",
                                     headers={"Authorization": f"Bearer {k}"})
        urllib.request.urlopen(req, timeout=15)
        return f"✓ VÁLIDA   (huella {huella(k)}, {len(k)} caracteres)"
    except urllib.error.HTTPError as e:
        motivo = {401: "INVÁLIDA o revocada", 429: "sin saldo o límite alcanzado (429)",
                  403: "sin permiso para whisper-1 (403: revisa los permisos/proyecto de la clave)"}.get(e.code, f"HTTP {e.code}")
        return f"✗ {motivo}   (huella {huella(k)}, {len(k)} caracteres)"
    except Exception as e:
        return f"? no se pudo probar: {type(e).__name__}"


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


asyncio.run(main())
