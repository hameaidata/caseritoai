#!/usr/bin/env python3
"""
[v2] CaseritoAI — herramienta de integraciones de infraestructura.

Fuente única de configuración: infra/aws/caseritoai-lambda-env.json
(ignorado por git; plantilla en caseritoai-lambda-env.json.example).

Comandos
--------
  verificar     Valida formato de cada variable y prueba la conexión real con
                cada servicio (Neon, Upstash Redis, OpenAI, Culqi, correo,
                AWS Lambda/DynamoDB/API Gateway, dominio público), midiendo
                la latencia de cada uno. No modifica nada.
  inventario    Lista (solo lectura) todos los recursos AWS de CaseritoAI con
                sus IDs, y advierte de recursos parecidos que NO son del
                proyecto. Base para README_2 (verificación) y README_3 (borrado).
  sincronizar   Compara el archivo con las variables de entorno de las Lambdas
                caseritoai-api y caseritoai-ws (y opcionalmente con los
                secrets de GitHub Actions) y muestra qué cambiaría.
                Solo aplica con --aplicar.

Uso (desde la raíz del repo, con el venv del backend activado y las
credenciales de AWS CLI configuradas — `aws configure` / perfil):

  python infra/scripts/caseritoai_infra.py verificar
  python infra/scripts/caseritoai_infra.py verificar --solo-formato
  python infra/scripts/caseritoai_infra.py sincronizar                # simulación
  python infra/scripts/caseritoai_infra.py sincronizar --aplicar
  python infra/scripts/caseritoai_infra.py sincronizar --aplicar --github

Seguridad: NUNCA imprime valores de secretos — solo nombres, estado y,
cuando hace falta comparar, una huella de 6 caracteres (SHA-256).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

RAIZ = Path(__file__).resolve().parents[2]
ARCHIVO_ENV = RAIZ / "infra" / "aws" / "caseritoai-lambda-env.json"
DIR_MIGRACIONES = RAIZ / "backend" / "alembic" / "versions"

LAMBDA_API = "caseritoai-api"
LAMBDA_WS = "caseritoai-ws"
TABLA_WS = "caseritoai-ws-connections"
DOMINIO = "https://caseritoai.hameraidata.com"
REPO_GITHUB = "hameaidata/caseritoai"
LIMITE_ENV_LAMBDA = 4096  # bytes, límite de AWS para variables de entorno

TIMEOUT = 8.0


# [APRENDE] Este script usa boto3 (el SDK oficial de AWS para Python). boto3
# toma las credenciales del mismo lugar que el AWS CLI (~/.aws/credentials,
# creado con `aws configure`), así que no hace falta poner claves de AWS
# en ningún archivo del proyecto.

# ── Catálogo de variables ────────────────────────────────────────────────────

@dataclass
class Var:
    nombre: str
    servicio: str
    requerida: bool = False
    en_ws: bool = False          # también va a la Lambda caseritoai-ws
    github: bool = False         # también es secret de GitHub Actions
    patron: str | None = None    # regex de formato
    ayuda: str = ""


# [APRENDE] El catálogo es la "documentación ejecutable" de la configuración:
# cada variable dice a qué servicio pertenece, si es obligatoria, a qué Lambda
# va y qué formato debe tener. Así un error de formato se detecta en tu PC y
# no en producción.
CATALOGO: list[Var] = [
    Var("DEBUG", "App", ayuda="Siempre false en producción."),
    Var("SECRET_KEY", "App / sesiones", requerida=True, en_ws=True, patron=r".{32,}",
        ayuda="Firma de JWT. Mín. 32 caracteres. Idéntica en api y ws. Cambiarla cierra TODAS las sesiones."),
    Var("DATABASE_URL", "Neon PostgreSQL", requerida=True, github=True,
        patron=r"^postgresql\+asyncpg://[^:]+:[^@]+@[^/]+/[^?]+\?.*ssl=require",
        ayuda="Connection string POOLED de Neon (host con -pooler), formato postgresql+asyncpg://...?ssl=require"),
    Var("REDIS_URL", "Upstash Redis", en_ws=True, patron=r"^rediss://",
        ayuda="Upstash → base → 'Connect' → redis-py. Siempre rediss:// (TLS)."),
    Var("OPENAI_API_KEY", "OpenAI (voz)", patron=r"^sk-",
        ayuda="Clave global de respaldo. Prioridad: clave del negocio → clave del sistema (panel admin) → esta."),
    Var("CULQI_PUBLIC_KEY", "Culqi (pagos)", github=True, patron=r"^pk_(live|test)_",
        ayuda="Panel Culqi → Desarrollo → API Keys. pk_live_ en producción."),
    Var("CULQI_SECRET_KEY", "Culqi (pagos)", github=True, patron=r"^sk_(live|test)_",
        ayuda="Debe ser del mismo modo (live/test) que la pública."),
    Var("RESEND_API_KEY", "Correo (Resend)", patron=r"^re_",
        ayuda="Opción 1 de correo. Si está vacía se usa SMTP."),
    Var("SMTP_HOST", "Correo (SMTP)"), Var("SMTP_PORT", "Correo (SMTP)", patron=r"^\d+$"),
    Var("SMTP_USER", "Correo (SMTP)"), Var("SMTP_PASSWORD", "Correo (SMTP)"), Var("SMTP_FROM", "Correo (SMTP)"),
    Var("CRON_SECRET", "Cron de suscripciones", requerida=True, github=True, patron=r".{24,}",
        ayuda="Mismo valor en la Lambda y en el secret de GitHub (lo sincroniza este script)."),
    Var("ENABLE_INTERNAL_SCHEDULER", "Cron de suscripciones", patron=r"^(false|False|0)$",
        ayuda="Siempre false en Lambda (el cron lo dispara GitHub Actions)."),
    Var("WS_MANAGEMENT_ENDPOINT", "Tiempo real (API Gateway)",
        patron=r"^https://[a-z0-9]+\.execute-api\.[a-z0-9-]+\.amazonaws\.com/\w+$",
        ayuda="https://{api-id}.execute-api.{region}.amazonaws.com/{stage}"),
    Var("AWS_DYNAMODB_TABLE_CONEXIONES", "Tiempo real (DynamoDB)", en_ws=True),
    Var("REDIS_TIMEOUT_SECONDS", "Upstash Redis", en_ws=True, patron=r"^\d+(\.\d+)?$"),
    Var("SESSION_CACHE_TTL_SECONDS", "Upstash Redis", patron=r"^\d+$"),
    Var("VALIDAR_SESIONES", "App / sesiones", patron=r"^(true|false|True|False|1|0)$"),
    Var("TRIAL_DAYS", "Suscripciones", patron=r"^\d+$"),
    Var("TRIAL_OPERATIONS_PER_DAY", "Suscripciones", patron=r"^\d+$"),
    Var("PLAN_PRICE_CENTS", "Suscripciones", patron=r"^\d+$"),
    Var("PLAN_NAME", "Suscripciones"),
]
POR_NOMBRE = {v.nombre: v for v in CATALOGO}
# Variables que Lambda define sola y no se pueden setear
RESERVADAS_AWS = {"AWS_REGION", "AWS_DEFAULT_REGION", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
                  "AWS_SESSION_TOKEN", "AWS_LAMBDA_FUNCTION_NAME"}


# ── Utilidades ───────────────────────────────────────────────────────────────

class C:
    OK = "\033[32m"; WARN = "\033[33m"; ERR = "\033[31m"; DIM = "\033[2m"; FIN = "\033[0m"


if os.name == "nt":
    os.system("")  # habilita colores ANSI en la consola de Windows


# [APRENDE] Una "huella" (fingerprint) son los primeros caracteres del hash
# SHA-256 del valor: permite saber si dos secretos son IGUALES sin mostrarlos
# (el hash no se puede revertir para obtener el secreto).
def huella(valor: str) -> str:
    return hashlib.sha256(valor.encode()).hexdigest()[:6] if valor else "------"


def cargar_env(ruta: Path) -> dict[str, str]:
    if not ruta.exists():
        sys.exit(f"{C.ERR}No existe {ruta}.{C.FIN} Copia la plantilla:\n"
                 f"  copy infra\\aws\\caseritoai-lambda-env.json.example infra\\aws\\caseritoai-lambda-env.json")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    variables = datos.get("Variables", datos)
    return {k: "" if v is None else str(v) for k, v in variables.items()}


@dataclass
class Resultado:
    nivel: str  # ok | warn | error | info
    servicio: str
    detalle: str
    ms: float | None = None


@dataclass
class Informe:
    filas: list[Resultado] = field(default_factory=list)

    def add(self, nivel, servicio, detalle, ms=None):
        self.filas.append(Resultado(nivel, servicio, detalle, ms))

    @property
    def errores(self):
        return [f for f in self.filas if f.nivel == "error"]

    def imprimir(self, titulo: str):
        print(f"\n== {titulo} ==")
        marca = {"ok": f"{C.OK}OK  {C.FIN}", "warn": f"{C.WARN}AVISO{C.FIN}",
                 "error": f"{C.ERR}ERROR{C.FIN}", "info": f"{C.DIM}INFO{C.FIN} "}
        for f in self.filas:
            lat = f" {C.DIM}({f.ms:.0f} ms){C.FIN}" if f.ms is not None else ""
            print(f"  {marca[f.nivel]} {f.servicio:<28} {f.detalle}{lat}")


# ── 1) Formato ───────────────────────────────────────────────────────────────

def validar_formato(env: dict[str, str]) -> Informe:
    inf = Informe()
    for v in CATALOGO:
        valor = env.get(v.nombre, "")
        if valor and not _real(valor):
            inf.add("warn", v.nombre, "es un PLACEHOLDER sin llenar (COPIA_AQUI_...) — se tratará como vacía")
            continue
        if not valor:
            if v.requerida:
                inf.add("error", v.nombre, f"falta (obligatoria) — {v.ayuda}")
            continue
        if v.patron and not re.search(v.patron, valor):
            inf.add("error" if v.requerida else "warn", v.nombre, f"formato inesperado — {v.ayuda}")
        else:
            inf.add("ok", v.nombre, f"{v.servicio} · huella {huella(valor)}")

    for k in env:
        if k in RESERVADAS_AWS:
            inf.add("error", k, "variable reservada por Lambda: quítala del archivo")
        elif k not in POR_NOMBRE:
            inf.add("warn", k, "no la usa el backend (¿obsoleta?)")

    if env.get("DEBUG", "").lower() == "true":
        inf.add("error", "DEBUG", "true en producción: expone /docs y crea tablas sin Alembic")
    db = env.get("DATABASE_URL", "")
    if db and "-pooler" not in (urlparse(db.replace("+asyncpg", "")).hostname or ""):
        inf.add("warn", "DATABASE_URL", "no es el host -pooler de Neon: con Lambda puedes agotar conexiones")
    pk, sk = env.get("CULQI_PUBLIC_KEY", ""), env.get("CULQI_SECRET_KEY", "")
    if pk and sk:
        modo_pk = "live" if "_live_" in pk else "test" if "_test_" in pk else "?"
        modo_sk = "live" if "_live_" in sk else "test" if "_test_" in sk else "?"
        if modo_pk != modo_sk:
            inf.add("error", "CULQI_*", f"modos distintos: pública={modo_pk}, secreta={modo_sk}")
        elif modo_pk == "test":
            inf.add("warn", "CULQI_*", "claves de PRUEBA: en producción no se cobrará de verdad")
    if not env.get("RESEND_API_KEY") and not (env.get("SMTP_HOST") and env.get("SMTP_USER") and env.get("SMTP_PASSWORD")):
        inf.add("warn", "Correo", "ni Resend ni SMTP configurados: recuperar contraseña no enviará correos")
    if not env.get("REDIS_URL"):
        inf.add("warn", "REDIS_URL", "vacía: sesiones en modo solo-Postgres (más lento, sin revocación en WebSocket)")
    return inf


# ── 2) Conectividad ──────────────────────────────────────────────────────────

def _cronometro():
    t = time.perf_counter()
    return lambda: (time.perf_counter() - t) * 1000


def _head_alembic() -> str | None:
    revs, bajas = set(), set()
    for f in DIR_MIGRACIONES.glob("*.py"):
        txt = f.read_text(encoding="utf-8")
        r = re.search(r"^revision[^=]*=\s*['\"]([^'\"]+)", txt, re.M)
        d = re.search(r"^down_revision[^=]*=\s*['\"]([^'\"]+)", txt, re.M)
        if r:
            revs.add(r.group(1))
        if d:
            bajas.add(d.group(1))
    heads = revs - bajas
    return heads.pop() if len(heads) == 1 else None


PLACEHOLDERS = ("", "pk_test_...", "sk_test_...")


def _real(valor: str | None) -> str:
    """Trata como vacío los placeholders de siembra y los COPIA_AQUI_..."""
    v = (valor or "").strip()
    return "" if v in PLACEHOLDERS or v.upper().startswith("COPIA_AQUI") else v


async def probar_neon(env, inf: Informe, efectivas: dict):
    url = env.get("DATABASE_URL")
    if not url:
        return
    try:
        import asyncpg
    except ImportError:
        return inf.add("warn", "Neon PostgreSQL", "instala las dependencias del backend (pip install -r backend/requirements.txt)")
    dsn = url.replace("postgresql+asyncpg://", "postgresql://").replace("ssl=require", "sslmode=require")
    t = _cronometro()
    try:
        conn = await asyncio.wait_for(asyncpg.connect(dsn, timeout=TIMEOUT), TIMEOUT + 2)
        ms_conexion = t()
        try:
            t2 = _cronometro()
            version = await conn.fetchval("show server_version")
            ms_query = t2()
            actual = await conn.fetchval("select version_num from alembic_version limit 1")
            # Claves EFECTIVAS: la BD (panel admin) tiene prioridad sobre el entorno
            cfg = await conn.fetchrow("select culqi_public_key, culqi_secret_key, openai_api_key, "
                                      "max_dispositivos_por_negocio from configuracion_sistema where id = 1")
            negocios_con_openai = await conn.fetchval(
                "select count(*) from configuracion_negocio where coalesce(openai_api_key,'') <> ''")
            excedidos = await conn.fetchval("""
                select count(*) from (
                  select s.negocio_id, count(*) n from sesiones_usuario s
                  where s.activo and s.expires_at > now() group by s.negocio_id) a
                left join configuracion_negocio cn on cn.negocio_id = a.negocio_id
                cross join configuracion_sistema cs
                where cs.id = 1 and a.n > coalesce(cn.max_dispositivos, cs.max_dispositivos_por_negocio)""")
        finally:
            await conn.close()
        inf.add("ok", "Neon PostgreSQL", f"PostgreSQL {version} · conexión {ms_conexion:.0f} ms (incluye TLS"
                f"{' y posible despertar de Neon' if ms_conexion > 800 else ''})", ms_query)
        if cfg:
            for clave, col, var in (("culqi_pk", "culqi_public_key", "CULQI_PUBLIC_KEY"),
                                    ("culqi_sk", "culqi_secret_key", "CULQI_SECRET_KEY"),
                                    ("openai", "openai_api_key", "OPENAI_API_KEY")):
                en_bd, en_env = _real(cfg[col]), _real(env.get(var))
                efectivas[clave] = en_bd or en_env
                origen = "BD (panel admin)" if en_bd else ("entorno" if en_env else "NINGUNO")
                nivel = "ok" if efectivas[clave] else ("info" if clave == "openai" and negocios_con_openai else "error")
                inf.add(nivel, f"Clave efectiva {var}", f"origen: {origen}"
                        + (f" · huella {huella(efectivas[clave])}" if efectivas[clave] else ""))
            inf.add("info", "OpenAI por negocio", f"{negocios_con_openai} negocio(s) con clave propia")
            inf.add("warn" if excedidos else "ok", "Límite de dispositivos",
                    f"{excedidos} negocio(s) con más sesiones activas que su límite "
                    f"(default {cfg['max_dispositivos_por_negocio']})"
                    + (" — al validar sesiones v2 los más antiguos deberán re-loguearse" if excedidos else ""))
        head = _head_alembic()
        if head and actual != head:
            inf.add("warn", "Neon · migraciones", f"BD en '{actual}', el código espera '{head}' (se aplica en el próximo deploy)")
        elif head:
            inf.add("ok", "Neon · migraciones", f"al día ('{actual}')")
    except Exception as e:
        inf.add("error", "Neon PostgreSQL", f"no conecta: {type(e).__name__}: {str(e)[:120]}", t())


async def probar_redis(env, inf: Informe):
    url = env.get("REDIS_URL")
    if not url:
        return
    try:
        import redis.asyncio as aioredis
    except ImportError:
        return inf.add("warn", "Upstash Redis", "falta la librería redis (pip install -r backend/requirements.txt)")
    t = _cronometro()
    cli = aioredis.from_url(url, decode_responses=True, socket_timeout=TIMEOUT, socket_connect_timeout=TIMEOUT)
    try:
        await cli.ping()
        ms_conexion = t()
        t2 = _cronometro()
        clave = "cai:verificacion"
        await cli.set(clave, "ok", ex=30)
        leido = await cli.get(clave)
        await cli.delete(clave)
        ms_op = t2()
        sesiones = 0
        async for _ in cli.scan_iter(match="cai:sess:*", count=200):
            sesiones += 1
            if sesiones >= 10000:
                break
        if leido != "ok":
            inf.add("error", "Upstash Redis", "SET/GET no devolvió el valor escrito")
        else:
            inf.add("ok", "Upstash Redis", f"PING + SET/GET/DEL · conexión {ms_conexion:.0f} ms · "
                    f"{sesiones} sesiones en caché", ms_op)
    except Exception as e:
        inf.add("error", "Upstash Redis", f"no conecta: {type(e).__name__}: {str(e)[:120]}", t())
    finally:
        try:
            await cli.aclose()
        except Exception:
            pass


async def probar_openai(env, inf: Informe, efectivas: dict):
    clave = efectivas.get("openai", _real(env.get("OPENAI_API_KEY")))
    if not clave:
        return inf.add("info", "OpenAI", "sin clave global (BD ni entorno): solo funcionará la voz de negocios con clave propia")
    import httpx
    async with httpx.AsyncClient(timeout=TIMEOUT, headers={"Authorization": f"Bearer {clave}"}) as http:
        for modelo in ("whisper-1", "gpt-4o", "gpt-4o-mini"):  # consultas gratuitas, no generan costo
            t = _cronometro()
            try:
                r = await http.get(f"https://api.openai.com/v1/models/{modelo}")
                if r.status_code == 200:
                    inf.add("ok", f"OpenAI · {modelo}", "modelo accesible con esta clave", t())
                elif r.status_code == 401:
                    return inf.add("error", "OpenAI", "clave inválida o revocada (401)", t())
                else:
                    inf.add("error", f"OpenAI · {modelo}", f"HTTP {r.status_code}: {r.text[:100]}", t())
            except Exception as e:
                return inf.add("error", "OpenAI", f"sin conexión: {type(e).__name__}", t())


async def probar_culqi(env, inf: Informe, efectivas: dict):
    sk = efectivas.get("culqi_sk", _real(env.get("CULQI_SECRET_KEY")))
    if not sk:
        motivo = "ni en la BD ni en el entorno" if "culqi_sk" in efectivas else "en el entorno, y no se pudo leer la BD"
        return inf.add("error" if "culqi_sk" in efectivas else "warn", "Culqi", f"sin clave secreta real {motivo}")
    import httpx
    t = _cronometro()
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as http:
            # Solo LECTURA: lista 1 cargo. No crea cargos ni mueve dinero.
            r = await http.get("https://api.culqi.com/v2/charges", params={"limit": 1},
                               headers={"Authorization": f"Bearer {sk}"})
        if r.status_code == 200:
            modo = "LIVE" if sk.startswith("sk_live_") else "TEST" if sk.startswith("sk_test_") else "?"
            inf.add("ok" if modo == "LIVE" else "warn", "Culqi",
                    f"clave secreta válida · modo {modo} (consulta de solo lectura)", t())
        elif r.status_code in (401, 403):
            inf.add("error", "Culqi", f"clave secreta rechazada (HTTP {r.status_code})", t())
        else:
            inf.add("warn", "Culqi", f"HTTP {r.status_code} inesperado: {r.text[:100]}", t())
    except Exception as e:
        inf.add("error", "Culqi", f"sin conexión: {type(e).__name__}", t())


async def probar_correo(env, inf: Informe):
    import httpx
    if env.get("RESEND_API_KEY"):
        t = _cronometro()
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as http:
                r = await http.get("https://api.resend.com/domains",
                                   headers={"Authorization": f"Bearer {env['RESEND_API_KEY']}"})
            nivel = "ok" if r.status_code == 200 else "error"
            inf.add(nivel, "Correo · Resend", "clave válida" if nivel == "ok" else f"HTTP {r.status_code}", t())
        except Exception as e:
            inf.add("error", "Correo · Resend", f"sin conexión: {type(e).__name__}", t())
        return
    if env.get("SMTP_HOST"):
        import smtplib, ssl
        t = _cronometro()
        try:
            def _login():
                with smtplib.SMTP(env["SMTP_HOST"], int(env.get("SMTP_PORT") or 587), timeout=TIMEOUT) as s:
                    s.starttls(context=ssl.create_default_context())
                    s.ehlo()
                    # [v2.1] un solo AUTH PLAIN: muestra el 535 real en vez de "Connection closed"
                    s.user, s.password = env.get("SMTP_USER", "").strip(), env.get("SMTP_PASSWORD", "").strip()
                    s.auth("PLAIN", s.auth_plain)
            await asyncio.to_thread(_login)  # solo autentica, NO envía ningún correo
            inf.add("ok", "Correo · SMTP", f"login correcto en {env['SMTP_HOST']} (no se envió correo)", t())
        except Exception as e:
            detalle = f"{type(e).__name__}: {str(e)[:120]}"
            if isinstance(e, smtplib.SMTPAuthenticationError):
                detalle = (f"{e.smtp_code}: Gmail rechazó SMTP_PASSWORD — usa una CONTRASEÑA DE APLICACIÓN "
                           "nueva (myaccount.google.com → Seguridad), no la contraseña normal")
            inf.add("error", "Correo · SMTP", detalle, t())


def probar_aws(env, inf: Informe):
    try:
        import boto3
        from botocore.config import Config
    except ImportError:
        return inf.add("warn", "AWS", "falta boto3 (pip install -r backend/requirements.txt)")
    cfg = Config(connect_timeout=TIMEOUT, read_timeout=TIMEOUT, retries={"max_attempts": 1})
    t = _cronometro()
    try:
        ident = boto3.client("sts", config=cfg).get_caller_identity()
        inf.add("ok", "AWS · credenciales", f"cuenta {ident['Account']} · {ident['Arn'].split(':')[-1]}", t())
    except Exception as e:
        return inf.add("error", "AWS · credenciales", f"{type(e).__name__}: configura `aws configure` ({str(e)[:80]})", t())

    lam = boto3.client("lambda", config=cfg)
    for fn in (LAMBDA_API, LAMBDA_WS):
        t = _cronometro()
        try:
            c = lam.get_function_configuration(FunctionName=fn)
            estado = f"{c.get('State')}/{c.get('LastUpdateStatus')}"
            vars_ = c.get("Environment", {}).get("Variables", {})
            inf.add("ok" if c.get("State") == "Active" else "warn", f"Lambda {fn}",
                    f"{estado} · {c.get('MemorySize')} MB · {c.get('Timeout')} s · {len(vars_)} variables", t())
        except Exception as e:
            inf.add("error", f"Lambda {fn}", f"{type(e).__name__}: {str(e)[:100]}", t())

    t = _cronometro()
    try:
        tabla = env.get("AWS_DYNAMODB_TABLE_CONEXIONES") or TABLA_WS
        d = boto3.client("dynamodb", config=cfg).describe_table(TableName=tabla)["Table"]
        inf.add("ok", "DynamoDB", f"{tabla}: {d['TableStatus']} · {d.get('ItemCount', 0)} conexiones (aprox.)", t())
    except Exception as e:
        inf.add("error", "DynamoDB", f"{type(e).__name__}: {str(e)[:100]}", t())

    ws = env.get("WS_MANAGEMENT_ENDPOINT")
    if ws:
        api_id = urlparse(ws).hostname.split(".")[0]
        t = _cronometro()
        try:
            a = boto3.client("apigatewayv2", config=cfg).get_api(ApiId=api_id)
            inf.add("ok", "API Gateway WebSocket", f"{a['Name']} ({a['ProtocolType']}) · {a['ApiEndpoint']}", t())
        except Exception as e:
            inf.add("error", "API Gateway WebSocket", f"{type(e).__name__}: {str(e)[:100]}", t())


async def probar_http_publico(inf: Informe):
    import httpx
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as http:
        for nombre, url in (("Dominio público /health", f"{DOMINIO}/health"),):
            t = _cronometro()
            try:
                r = await http.get(url, params={"v": int(time.time())})
                if r.status_code == 200 and '"status":"ok"' in r.text.replace(" ", ""):
                    inf.add("ok", nombre, r.text[:80], t())
                else:
                    inf.add("error", nombre, f"HTTP {r.status_code} — revisar CNAME en Hostinger / CloudFront", t())
            except Exception as e:
                inf.add("error", nombre, f"{type(e).__name__} — DNS o CloudFront", t())


# [APRENDE] asyncio.gather ejecuta varias pruebas de red EN PARALELO: el
# tiempo total es el de la más lenta, no la suma de todas.
async def _conectividad(env) -> Informe:
    inf = Informe()
    efectivas: dict = {}
    # Neon primero: de ahí salen las claves efectivas de Culqi y OpenAI
    await asyncio.gather(probar_neon(env, inf, efectivas), probar_redis(env, inf), probar_http_publico(inf))
    await asyncio.gather(probar_openai(env, inf, efectivas), probar_culqi(env, inf, efectivas),
                         probar_correo(env, inf))
    await asyncio.to_thread(probar_aws, env, inf)
    return inf


def cmd_verificar(args) -> int:
    env = cargar_env(Path(args.archivo))
    formato = validar_formato(env)
    formato.imprimir(f"Formato de variables ({args.archivo})")
    errores = len(formato.errores)
    if not args.solo_formato:
        con = asyncio.run(_conectividad(env))
        con.imprimir("Conexión con cada servicio")
        errores += len(con.errores)
    print(f"\n{C.ERR if errores else C.OK}{errores} error(es).{C.FIN}")
    return 1 if errores else 0


# ── 3) Sincronización ────────────────────────────────────────────────────────

def entorno_objetivo(env: dict[str, str], funcion: str) -> dict[str, str]:
    limpio = {k: v for k, v in env.items() if _real(v) and k not in RESERVADAS_AWS}
    if funcion == LAMBDA_WS:
        return {k: v for k, v in limpio.items() if POR_NOMBRE.get(k) and POR_NOMBRE[k].en_ws}
    return limpio


# [APRENDE] Patrón "plan → aplicar" (el mismo que usa Terraform): primero se
# calcula y muestra qué cambiaría; solo con --aplicar se ejecuta. Por defecto
# hace MERGE: las variables que la Lambda tiene y el archivo no, se conservan.
def plan_cambios(actual: dict[str, str], objetivo: dict[str, str], reemplazar: bool):
    nuevo = dict(objetivo) if reemplazar else {**actual, **objetivo}
    cambios = []
    for k in sorted(set(actual) | set(nuevo)):
        a, n = actual.get(k), nuevo.get(k)
        if a == n:
            continue
        if a is None:
            cambios.append(("agrega", k, huella(n)))
        elif n is None:
            cambios.append(("quita", k, huella(a)))
        else:
            cambios.append(("cambia", k, f"{huella(a)} → {huella(n)}"))
    conservadas = sorted(set(actual) - set(objetivo)) if not reemplazar else []
    return nuevo, cambios, conservadas


def _gh_disponible() -> bool:
    if not shutil.which("gh"):
        print(f"  {C.ERR}No está instalado GitHub CLI (gh).{C.FIN} https://cli.github.com → luego `gh auth login`")
        return False
    r = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
    if r.returncode != 0:
        print(f"  {C.ERR}gh no está autenticado.{C.FIN} Ejecuta `gh auth login`.")
        return False
    return True


def sincronizar_github(env: dict[str, str], aplicar: bool) -> bool:
    print("\n== GitHub Actions (secrets y variables) ==")
    secrets = {v.nombre: _real(env.get(v.nombre)) for v in CATALOGO if v.github}
    secrets["API_URL"] = DOMINIO
    if env.get("WS_MANAGEMENT_ENDPOINT"):
        # wss://{api-id}.execute-api.{region}.amazonaws.com/{stage} — mismo API, protocolo de cliente
        variables = {"EXPO_PUBLIC_WS_URL": env["WS_MANAGEMENT_ENDPOINT"].replace("https://", "wss://", 1)}
    else:
        variables = {}
    for nombre, valor in secrets.items():
        if not valor:
            print(f"  {C.WARN}omite{C.FIN}  secret {nombre} (vacío en el archivo)")
            continue
        print(f"  {'aplica' if aplicar else 'simula'} secret   {nombre:<22} huella {huella(valor)}")
    for nombre, valor in variables.items():
        print(f"  {'aplica' if aplicar else 'simula'} variable {nombre:<22} {valor}")  # no es secreto
    print(f"  {C.DIM}AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_REGION y los secrets de Android no se tocan.{C.FIN}")
    if not aplicar:
        return True
    if not _gh_disponible():
        return False
    ok = True
    for nombre, valor in secrets.items():
        if not valor:
            continue
        # El valor viaja por stdin: nunca aparece en la línea de comandos ni en el historial
        r = subprocess.run(["gh", "secret", "set", nombre, "-R", REPO_GITHUB], input=valor,
                           capture_output=True, text=True)
        ok &= r.returncode == 0
        print(f"  {'OK   ' if r.returncode == 0 else 'ERROR'} secret {nombre} {r.stderr.strip()[:100]}")
    for nombre, valor in variables.items():
        r = subprocess.run(["gh", "variable", "set", nombre, "-R", REPO_GITHUB, "--body", valor],
                           capture_output=True, text=True)
        ok &= r.returncode == 0
        print(f"  {'OK   ' if r.returncode == 0 else 'ERROR'} variable {nombre} {r.stderr.strip()[:100]}")
    return ok


def cmd_sincronizar(args) -> int:
    env = cargar_env(Path(args.archivo))
    formato = validar_formato(env)
    if formato.errores:
        formato.imprimir("Formato de variables")
        print(f"\n{C.ERR}Corrige los errores de formato antes de sincronizar.{C.FIN}")
        return 1

    import boto3
    lam = boto3.client("lambda")
    modo = "APLICANDO" if args.aplicar else "SIMULACIÓN (usa --aplicar para escribir)"
    print(f"\n== Lambdas — {modo} ==")
    hubo_error = False
    for fn in (LAMBDA_API, LAMBDA_WS):
        try:
            conf = lam.get_function_configuration(FunctionName=fn)
        except Exception as e:
            print(f"  {C.ERR}{fn}: {type(e).__name__}: {str(e)[:120]}{C.FIN}")
            hubo_error = True
            continue
        actual = conf.get("Environment", {}).get("Variables", {})
        nuevo, cambios, conservadas = plan_cambios(actual, entorno_objetivo(env, fn), args.reemplazar)
        tam = len(json.dumps(nuevo).encode())
        print(f"\n  {fn}: {len(actual)} → {len(nuevo)} variables · {tam} / {LIMITE_ENV_LAMBDA} bytes")
        for tipo, k, det in cambios:
            color = {"agrega": C.OK, "cambia": C.WARN, "quita": C.ERR}[tipo]
            print(f"    {color}{tipo:<7}{C.FIN} {k:<30} {C.DIM}{det}{C.FIN}")
        if conservadas:
            print(f"    {C.DIM}se conservan (no están en el archivo): {', '.join(conservadas)}{C.FIN}")
        if not cambios:
            print(f"    {C.OK}sin cambios{C.FIN}")
            continue
        if tam > LIMITE_ENV_LAMBDA:
            print(f"    {C.ERR}supera el límite de 4 KB de Lambda{C.FIN}")
            hubo_error = True
            continue
        if fn == LAMBDA_API and any(k == "SECRET_KEY" and t == "cambia" for t, k, _ in cambios) and not args.rotar_secret_key:
            print(f"    {C.ERR}SECRET_KEY cambiaría: eso cierra la sesión de TODOS los usuarios. "
                  f"Si es intencional, agrega --rotar-secret-key.{C.FIN}")
            hubo_error = True
            continue
        if args.aplicar:
            lam.update_function_configuration(FunctionName=fn, Environment={"Variables": nuevo})
            lam.get_waiter("function_updated").wait(FunctionName=fn)
            print(f"    {C.OK}actualizada{C.FIN}")

    if args.github and not sincronizar_github(env, args.aplicar):
        hubo_error = True
    if not args.aplicar:
        print(f"\n{C.DIM}Nada se modificó. Revisa el plan y repite con --aplicar.{C.FIN}")
    return 1 if hubo_error else 0


# ── 4) Inventario (solo lectura) ─────────────────────────────────────────────
# [APRENDE] Antes de borrar o auditar, hay que saber QUÉ existe. Este comando
# busca cada recurso de CaseritoAI por su nombre exacto y, además, todo lo que
# tenga la etiqueta (tag) Project=caseritoai — README_DEPLOY.md crea casi todo
# con esa etiqueta justamente para poder encontrarlo después. También señala
# recursos que se PARECEN pero NO son del proyecto (la landing de
# hameraidata.com usa otra distribución de CloudFront) para no borrarlos.

ALIAS_API = "caseritoai.hameraidata.com"
NOMBRE_API_WS = "caseritoai-ws-api"
ROLES = ("caseritoai-lambda-execution-role", "caseritoai-ws-lambda-execution-role")
USUARIOS_IAM = ("caseritoai-ci-deploy", "caseritoai-operador")
LOG_GROUPS = ("/aws/lambda/caseritoai-api", "/aws/lambda/caseritoai-ws")
BUCKET_REPORTES = "caseritoai-reports"


def _inv(inf: Informe, nombre: str, fn):
    t = _cronometro()
    try:
        r = fn()
        if r is None:
            inf.add("info", nombre, "no existe")
        else:
            inf.add("ok", nombre, r)
    except Exception as e:
        codigo = getattr(e, "response", {}).get("Error", {}).get("Code", type(e).__name__)
        if codigo in ("ResourceNotFoundException", "NoSuchEntity", "RepositoryNotFoundException",
                      "NotFoundException", "404", "NoSuchBucket"):
            inf.add("info", nombre, "no existe")
        elif codigo in ("AccessDenied", "AccessDeniedException", "UnauthorizedOperation", "403"):
            inf.add("warn", nombre, "sin permiso para consultarlo (usa un usuario con caseritoai-operador-policy)")
        else:
            inf.add("error", nombre, f"{codigo}: {str(e)[:100]}")


def cmd_inventario(args) -> int:
    import boto3
    from botocore.config import Config
    cfg = Config(connect_timeout=TIMEOUT, read_timeout=TIMEOUT, retries={"max_attempts": 2})
    region = boto3.session.Session().region_name or "us-east-1"
    lam = boto3.client("lambda", config=cfg)
    iam = boto3.client("iam", config=cfg)
    inf = Informe()
    conocidos: set[str] = set()

    def lambda_(fn):
        def _():
            c = lam.get_function(FunctionName=fn)["Configuration"]
            conocidos.add(c["FunctionArn"])
            extra = ""
            if fn == LAMBDA_API:
                try:
                    extra = " · Function URL " + lam.get_function_url_config(FunctionName=fn)["FunctionUrl"]
                except Exception:
                    extra = " · sin Function URL"
            return f"{c['State']} · imagen {c.get('PackageType')}{extra}"
        return _

    for fn in (LAMBDA_API, LAMBDA_WS):
        _inv(inf, f"Lambda {fn}", lambda_(fn))

    def ecr():
        e = boto3.client("ecr", config=cfg)
        repo = e.describe_repositories(repositoryNames=["caseritoai-api"])["repositories"][0]
        conocidos.add(repo["repositoryArn"])
        n = sum(len(p["imageIds"]) for p in e.get_paginator("list_images").paginate(repositoryName="caseritoai-api"))
        return f"{repo['repositoryUri']} · {n} imágenes (una por deploy; sirven para rollback)"
    _inv(inf, "ECR caseritoai-api", ecr)

    for rol in ROLES:
        def _r(rol=rol):
            r = iam.get_role(RoleName=rol)["Role"]
            conocidos.add(r["Arn"])
            pol = [a["PolicyName"] for a in iam.list_attached_role_policies(RoleName=rol)["AttachedPolicies"]]
            inl = iam.list_role_policies(RoleName=rol)["PolicyNames"]
            return f"administradas: {', '.join(pol) or '-'} · inline: {', '.join(inl) or '-'}"
        _inv(inf, f"IAM rol {rol}", _r)

    for u in USUARIOS_IAM:
        def _u(u=u):
            usr = iam.get_user(UserName=u)["User"]
            conocidos.add(usr["Arn"])
            keys = iam.list_access_keys(UserName=u)["AccessKeyMetadata"]
            return f"{len(keys)} access key(s) · inline: {', '.join(iam.list_user_policies(UserName=u)['PolicyNames']) or '-'}"
        _inv(inf, f"IAM usuario {u}", _u)

    def dynamo():
        d = boto3.client("dynamodb", config=cfg).describe_table(TableName=TABLA_WS)["Table"]
        conocidos.add(d["TableArn"])
        return f"{d['TableStatus']} · ~{d.get('ItemCount', 0)} conexiones"
    _inv(inf, f"DynamoDB {TABLA_WS}", dynamo)

    def apigw():
        for a in boto3.client("apigatewayv2", config=cfg).get_apis().get("Items", []):
            if a["Name"] == NOMBRE_API_WS:
                conocidos.add(f"arn:aws:apigateway:{region}::/apis/{a['ApiId']}")
                return f"ApiId {a['ApiId']} · {a['ApiEndpoint']}"
        return None
    _inv(inf, f"API Gateway {NOMBRE_API_WS}", apigw)

    def cloudfront():
        cf = boto3.client("cloudfront", config=cfg)
        propia, ajenas = None, []
        for pag in cf.get_paginator("list_distributions").paginate():
            for d in pag.get("DistributionList", {}).get("Items", []) or []:
                alias = d.get("Aliases", {}).get("Items", []) or []
                if ALIAS_API in alias:
                    propia = d
                    conocidos.add(d["ARN"])
                elif any("hameraidata" in a for a in alias):
                    ajenas.append(f"{d['Id']} ({', '.join(alias)})")
        for a in ajenas:
            inf.add("warn", "CloudFront AJENA", f"{a} — NO es de CaseritoAI (landing): NO borrar")
        if not propia:
            return None
        return f"Id {propia['Id']} · {propia['DomainName']} · {'habilitada' if propia['Enabled'] else 'DESHABILITADA'}"
    _inv(inf, f"CloudFront ({ALIAS_API})", cloudfront)

    def acm():
        a = boto3.client("acm", region_name="us-east-1", config=cfg)  # CloudFront exige certificados en us-east-1
        for c in a.list_certificates()["CertificateSummaryList"]:
            if c["DomainName"] == ALIAS_API:
                conocidos.add(c["CertificateArn"])
                return f"{c['CertificateArn'].split('/')[-1]} · {c.get('Status', '?')} · en uso: {c.get('InUse', '?')}"
        return None
    _inv(inf, f"ACM certificado {ALIAS_API}", acm)

    def logs(nombre):
        def _():
            g = boto3.client("logs", config=cfg).describe_log_groups(logGroupNamePrefix=nombre)["logGroups"]
            g = [x for x in g if x["logGroupName"] == nombre]
            if not g:
                return None
            ret = g[0].get("retentionInDays")
            return f"{g[0].get('storedBytes', 0) / 1e6:.1f} MB · retención {ret or 'INFINITA (cuesta con el tiempo)'}{' días' if ret else ''}"
        return _
    for lg in LOG_GROUPS:
        _inv(inf, f"Logs {lg}", logs(lg))

    def s3():
        boto3.client("s3", config=cfg).head_bucket(Bucket=BUCKET_REPORTES)
        return "existe (el código actual NO lo usa)"
    _inv(inf, f"S3 {BUCKET_REPORTES}", s3)

    def etiquetados():
        tag = boto3.client("resourcegroupstaggingapi", config=cfg)
        extra = []
        for pag in tag.get_paginator("get_resources").paginate(TagFilters=[{"Key": "Project", "Values": ["caseritoai"]}]):
            for r in pag["ResourceTagMappingList"]:
                arn = r["ResourceARN"]
                if not any(arn == k or arn.startswith(k) or k.startswith(arn) for k in conocidos):
                    extra.append(arn)
        if extra:
            for arn in extra:
                inf.add("warn", "Etiquetado sin identificar", f"{arn} (tag Project=caseritoai, revísalo)")
        return f"{len(extra)} recurso(s) etiquetados fuera de la lista (región {region})"
    _inv(inf, "Búsqueda por tag Project=caseritoai", etiquetados)

    inf.imprimir(f"Inventario AWS de CaseritoAI (región {region}; CloudFront y ACM son globales/us-east-1)")
    print(f"\n{C.DIM}Recursos fuera de AWS (Neon, Upstash, Hostinger, GitHub, Play, Culqi, OpenAI): "
          f"ver infra/README_3_ELIMINACION.md{C.FIN}")
    return 1 if inf.errores else 0


# ── Rendimiento (solo lectura, salvo --memoria) ─────────────────────────────

def cmd_rendimiento(args) -> int:
    """[v2.1] Resume en qué se va el tiempo de la API, con datos reales de CloudWatch:
    arranques en frío, memoria, y tiempo por endpoint (total vs base de datos)."""
    import boto3
    from botocore.config import Config
    cfg = Config(connect_timeout=10, read_timeout=30, retries={"max_attempts": 2})
    lam = boto3.client("lambda", config=cfg)
    c = lam.get_function_configuration(FunctionName=LAMBDA_API)
    print(f"Lambda {LAMBDA_API}: {c['MemorySize']} MB · timeout {c['Timeout']} s · {c.get('Architectures', ['x86_64'])[0]}")
    if args.memoria:
        if not 128 <= args.memoria <= 10240:
            print("--memoria debe estar entre 128 y 10240 MB")
            return 1
        lam.update_function_configuration(FunctionName=LAMBDA_API, MemorySize=args.memoria)
        print(f"Memoria cambiada a {args.memoria} MB (en Lambda, más memoria = más CPU). "
              "Vuelve a medir en unas horas de uso.")
        return 0

    logs = boto3.client("logs", config=cfg)
    grupo = f"/aws/lambda/{LAMBDA_API}"
    fin = int(time.time())
    inicio = fin - args.horas * 3600

    def consulta(q):
        qid = logs.start_query(logGroupName=grupo, startTime=inicio, endTime=fin, queryString=q)["queryId"]
        while True:
            r = logs.get_query_results(queryId=qid)
            if r["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
                return [{f["field"]: f["value"] for f in fila} for fila in r.get("results", [])]
            time.sleep(1)

    rep = consulta(
        'filter @type = "REPORT" | stats count(*) as n, pct(@duration, 50) as p50, pct(@duration, 95) as p95, '
        'count(@initDuration) as frios, avg(@initDuration) as init, max(@maxMemoryUsed) / 1000000 as mem_max')
    if rep:
        r = rep[0]
        print(f"\nÚltimas {args.horas} h: {r.get('n')} invocaciones · duración p50 {float(r.get('p50') or 0):.0f} ms · "
              f"p95 {float(r.get('p95') or 0):.0f} ms")
        print(f"Arranques en frío: {r.get('frios')} (inicio promedio {float(r.get('init') or 0):.0f} ms) · "
              f"memoria máx. usada {float(r.get('mem_max') or 0):.0f} MB de {c['MemorySize']} MB")

    filas = consulta(
        'filter @message like /"rend": 1/ '
        '| parse @message /"m": "(?<m>[A-Z]+)", "p": "(?<p>[^"]+)", "s": (?<s>\\d+), "ms": (?<ms>\\d+), "db_ms": (?<db>\\d+), "q": (?<q>\\d+)/ '
        '| stats count(*) as n, pct(ms, 50) as p50, pct(ms, 95) as p95, pct(db, 50) as db50, avg(q) as consultas by m, p '
        '| sort n desc | limit 20')
    if not filas:
        print("\nAún no hay mediciones por endpoint (requiere el backend v2.1 desplegado y algo de uso).")
        return 0
    print(f"\n{'endpoint':<48}{'n':>6}{'p50':>8}{'p95':>8}{'BD p50':>8}{'consultas':>10}")
    for f in filas:
        print(f"{(f.get('m', '') + ' ' + f.get('p', ''))[:47]:<48}{f.get('n', ''):>6}"
              f"{float(f.get('p50') or 0):>7.0f}ms{float(f.get('p95') or 0):>6.0f}ms"
              f"{float(f.get('db50') or 0):>6.0f}ms{float(f.get('consultas') or 0):>10.1f}")
    errores = consulta(
        'filter @message like /"rend": 1/ '
        '| parse @message /"m": "(?<m>[A-Z]+)", "p": "(?<p>[^"]+)", "s": (?<s>\\d+)/ '
        '| filter s >= 400 | stats count(*) as n by s, m, p | sort n desc | limit 20')
    if errores:
        print(f"\n{'errores (código · endpoint)':<56}{'n':>6}")
        for f in errores:
            print(f"{(f.get('s', '') + ' · ' + f.get('m', '') + ' ' + f.get('p', ''))[:55]:<56}{f.get('n', ''):>6}")
    fallas = consulta(
        'filter @message like /Traceback|Task timed out|\\[ERROR\\]|Exception|Error al/ '
        '| fields @timestamp, @message | sort @timestamp desc | limit 12')
    if fallas:
        print("\nÚltimos errores del servidor (sin datos de clientes):")
        for f in fallas:
            msg = " ".join((f.get("@message") or "").split())
            print(f"  {f.get('@timestamp', '')[:19]}  {msg[:220]}")
    print("\nLectura: si 'BD p50' es casi todo el p50, el cuello es la base de datos (Neon); "
          "si los arranques en frío son muchos o la memoria es 128-512 MB, sube la memoria con --memoria 1024.")
    return 0


# ── CLI ──────────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="CaseritoAI — verificar y sincronizar integraciones")
    p.add_argument("--archivo", default=str(ARCHIVO_ENV), help="JSON de variables (por defecto infra/aws/caseritoai-lambda-env.json)")
    sub = p.add_subparsers(dest="comando", required=True)
    v = sub.add_parser("verificar", help="valida formato y prueba conexión con cada servicio")
    v.add_argument("--solo-formato", action="store_true", help="no hace llamadas de red")
    v.set_defaults(func=cmd_verificar)
    s = sub.add_parser("sincronizar", help="lleva el archivo a las Lambdas (y GitHub)")
    s.add_argument("--aplicar", action="store_true", help="escribe los cambios (sin esto solo simula)")
    s.add_argument("--github", action="store_true", help="también secrets/variables de GitHub Actions (requiere gh)")
    s.add_argument("--reemplazar", action="store_true", help="borra de la Lambda las variables que no estén en el archivo")
    s.add_argument("--rotar-secret-key", action="store_true", help="permite cambiar SECRET_KEY (cierra todas las sesiones)")
    s.set_defaults(func=cmd_sincronizar)
    i = sub.add_parser("inventario", help="lista los recursos AWS de CaseritoAI (solo lectura)")
    i.set_defaults(func=cmd_inventario)
    r = sub.add_parser("rendimiento", help="tiempos reales de la API desde CloudWatch (arranques en frío, BD, por endpoint)")
    r.add_argument("--horas", type=int, default=24, help="ventana a analizar (por defecto 24)")
    r.add_argument("--memoria", type=int, help="cambia la memoria de la Lambda de la API (MB) y termina")
    r.set_defaults(func=cmd_rendimiento)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
