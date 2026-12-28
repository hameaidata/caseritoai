"""
[v2.3] Enlaces de pago fuera de la app.

Un enlace = https://caserito.hameraidata.com/pagar?t=<token>
- token: 32 bytes aleatorios (secrets.token_urlsafe). En la BD solo su SHA-256.
- Vence a las HORAS_ENLACE_PAGO horas y es de un solo uso.
- Solo permite pagar el plan de ESE negocio: la página ve el nombre del negocio,
  su estado y los planes; nada de ventas, clientes ni otros datos.
"""
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_token
from app.models.suscripcion import EnlacePago


def url_de(token: str) -> str:
    return f"{settings.URL_PAGO_WEB}?t={token}"


async def crear(db: AsyncSession, negocio_id, origen: str = "panel", horas: Optional[int] = None) -> tuple[str, str, datetime]:
    """Crea un enlace (sin commit). Devuelve (token, url, expira_en)."""
    token = secrets.token_urlsafe(32)
    expira = datetime.now(timezone.utc) + timedelta(hours=horas or settings.HORAS_ENLACE_PAGO)
    db.add(EnlacePago(negocio_id=negocio_id, token_hash=hash_token(token), origen=origen, expira_en=expira))
    return token, url_de(token), expira


async def buscar_vigente(db: AsyncSession, token: str, bloquear: bool = False) -> EnlacePago:
    """El enlace del token, o 404/410 con un mensaje claro para la página."""
    if not token or len(token) < 20 or len(token) > 100:
        raise HTTPException(status_code=404, detail="Este enlace de pago no es válido.")
    q = select(EnlacePago).where(EnlacePago.token_hash == hash_token(token))
    if bloquear:
        q = q.with_for_update()
    enlace = (await db.execute(q)).scalar_one_or_none()
    if enlace is None:
        raise HTTPException(status_code=404, detail="Este enlace de pago no es válido.")
    if enlace.usado_en is not None:
        raise HTTPException(status_code=410, detail="Este enlace ya se usó para un pago. Si necesitas pagar de nuevo, pide un enlace nuevo.")
    expira = enlace.expira_en if enlace.expira_en.tzinfo else enlace.expira_en.replace(tzinfo=timezone.utc)
    if expira < datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Este enlace de pago venció. Pide uno nuevo por WhatsApp.")
    return enlace
