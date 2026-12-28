"""
[v2.3] Cifrado de secretos guardados en la base de datos: claves secretas de Culqi
y claves de OpenAI (lista en COLUMNAS_SECRETAS).

Por qué: si alguien obtuviera una copia de la base (Neon), con la clave secreta
podría cobrar o reembolsar en la cuenta Culqi. Cifrada, la copia no sirve sin la
clave de cifrado, que vive solo en las variables de la Lambda.

- Fernet (AES-128-CBC + HMAC-SHA256, de `cryptography`).
- Clave: CIFRADO_SECRETOS_KEY si está definida; si no, derivada de SECRET_KEY con
  HKDF-SHA256 (así no hace falta configurar nada nuevo).
  ⚠ Si se cambia SECRET_KEY (o CIFRADO_SECRETOS_KEY), los secretos cifrados ya no se
  pueden leer: hay que volver a pegar la clave secreta de Culqi en el panel.
- Formato guardado: "enc:v1:<token Fernet>". Un valor sin ese prefijo es de antes
  (texto plano): se lee tal cual y el job diario lo cifra (cifrar_pendientes).
"""
import base64
import logging
from functools import lru_cache
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

logger = logging.getLogger(__name__)

PREFIJO = "enc:v1:"


@lru_cache(maxsize=4)
def _fernet(material: str) -> Fernet:
    clave = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"caseritoai",
                 info=b"secretos-bd-v1").derive(material.encode())
    return Fernet(base64.urlsafe_b64encode(clave))


def _f() -> Fernet:
    from app.core.config import settings
    material = getattr(settings, "CIFRADO_SECRETOS_KEY", "") or settings.SECRET_KEY
    if not material:
        raise RuntimeError("Sin SECRET_KEY no se pueden cifrar secretos")
    return _fernet(material)


def cifrar(valor: Optional[str]) -> Optional[str]:
    if not valor or valor.startswith(PREFIJO):
        return valor
    return PREFIJO + _f().encrypt(valor.encode()).decode()


def descifrar(valor: Optional[str]) -> Optional[str]:
    if not valor or not valor.startswith(PREFIJO):
        return valor                                   # vacío o texto plano de antes
    try:
        return _f().decrypt(valor[len(PREFIJO):].encode()).decode()
    except InvalidToken:
        logger.error("No se pudo descifrar un secreto de la BD: ¿cambió SECRET_KEY o CIFRADO_SECRETOS_KEY? "
                     "Vuelve a guardar la clave secreta de Culqi en el panel.")
        return ""


class SecretoCifrado(TypeDecorator):
    """Columna de texto que se guarda cifrada y se lee descifrada (transparente)."""
    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return cifrar(value)

    def process_result_value(self, value, dialect):
        return descifrar(value)


# Columnas con secretos (tabla, columna). Todas usan SecretoCifrado en los modelos.
COLUMNAS_SECRETAS = [
    ("cuentas_culqi", "secret_key"),                 # clave secreta de cada cuenta Culqi
    ("configuracion_sistema", "culqi_secret_key"),   # clave Culqi antigua (respaldo)
    ("configuracion_sistema", "openai_api_key"),     # clave global de OpenAI
    ("configuracion_negocio", "openai_api_key"),     # clave propia de OpenAI de un negocio
]


async def cifrar_pendientes(db) -> int:
    """Cifra los secretos que aún están en texto plano (de antes de v2.3, o pegados a
    mano por SQL). Lo corre el job diario; es idempotente. Devuelve cuántos cifró."""
    from sqlalchemy import text
    total = 0
    for tabla, col in COLUMNAS_SECRETAS:
        filas = (await db.execute(text(
            f"select id, {col} as v from {tabla} where {col} is not null and {col} <> '' "
            f"and {col} not like 'enc:v1:%'"))).all()
        for fila in filas:
            await db.execute(text(f"update {tabla} set {col} = :v where id = :i"), {"v": cifrar(fila.v), "i": fila.id})
        total += len(filas)
    if total:
        await db.commit()
        logger.info("Secretos cifrados en la BD: %s", total)
    return total
