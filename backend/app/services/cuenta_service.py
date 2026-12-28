"""
[v2] Eliminación de cuentas — política de Google Play (User Data policy).

[APRENDE] Qué exige Google: si la app permite crear cuentas, el usuario debe
poder pedir que se elimine su cuenta y sus datos, (1) desde dentro de la app y
(2) desde una página web (para quien ya desinstaló la app). Esa URL se declara
en Play Console → Contenido de la app → Seguridad de los datos.

Reglas de CaseritoAI (decididas el 5-dic-2026):
  • DUEÑO/ADMIN pide eliminar → se elimina el NEGOCIO completo:
      - en el acto: negocio y TODOS sus usuarios desactivados, todas las
        sesiones revocadas (Postgres + Redis) → nadie puede entrar;
      - a los 30 días: el cron diario borra físicamente todos sus datos
        (purgar_negocios_vencidos);
      - dentro de esos 30 días: el dueño puede cancelar (cancelar_eliminacion).
  • EMPLEADO (no admin) pide eliminar → se elimina SU cuenta en el acto:
      se desactiva, se anonimizan nombre y correo y se cierran sus sesiones.
      Las ventas/movimientos que registró pertenecen al negocio y se
      conservan (es un registro contable del negocio, no dato personal suyo).
  • SUPERADMIN (dueño de la plataforma): no se elimina desde la app, para no
    dejar la plataforma sin administrador por un toque accidental.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_password_hash
from app.models.configuracion import SesionUsuario
from app.models.negocio import Negocio
from app.models.usuario import Usuario
from app.services import sesion_cache

logger = logging.getLogger(__name__)

DIAS_GRACIA = 30

# [APRENDE] Orden de borrado = de las tablas "hijas" a las "padres". Una fila
# no se puede borrar mientras otra tabla la referencie con una FOREIGN KEY
# (p. ej. detalles_venta → ventas), así que primero van las que referencian.
# Este orden se verificó contra el esquema real de las 13 migraciones, y
# tests/test_cuenta_v2.py comprueba que NINGUNA tabla con negocio_id quede
# fuera de la lista (si mañana se agrega una tabla nueva, el test falla).
# [v2.1] Tablas con negocio_id que NO se borran al purgar: solo se anonimizan.
# consumo_ia es el registro de costo de IA de la plataforma (segundos de audio,
# tokens, USD): sin datos personales una vez quitado el usuario.
CONSERVAR_ANONIMIZADO: dict[str, str] = {
    "consumo_ia": "UPDATE consumo_ia SET usuario_id = NULL WHERE negocio_id = :n",
}

ORDEN_PURGA: list[tuple[str, str]] = [
    ("enlaces_pago", "negocio_id = :n"),              # [v2.3] enlaces de pago fuera de la app
    ("actividad_diaria", "negocio_id = :n"),          # [v2.2] minutos de uso (estadística)
    ("reporte_cliente_resumen", "negocio_id = :n"),
    ("reporte_producto_resumen", "negocio_id = :n"),
    ("reporte_ventas_diario", "negocio_id = :n"),
    ("reporte_ventas_hora", "negocio_id = :n"),
    ("reporte_ventas_dia_semana", "negocio_id = :n"),
    ("reporte_financiero_mensual", "negocio_id = :n"),
    ("pagos_venta", "negocio_id = :n"),
    ("cambios_venta", "negocio_id = :n"),
    ("detalles_venta", "negocio_id = :n"),
    ("ventas", "negocio_id = :n"),
    ("movimientos_clientes", "negocio_id = :n"),
    ("alias_productos", "negocio_id = :n"),
    ("historial_precios", "negocio_id = :n"),
    ("aplicaciones_pago", "negocio_id = :n"),
    ("productos_proveedor", "negocio_id = :n"),
    ("kardex", "negocio_id = :n"),
    ("detalles_compra", "negocio_id = :n"),
    ("movimientos_proveedores", "negocio_id = :n"),
    ("productos", "negocio_id = :n"),
    ("categorias", "negocio_id = :n"),
    ("proveedores", "negocio_id = :n"),
    ("clientes", "negocio_id = :n"),
    ("pagos_suscripcion", "suscripcion_id IN (SELECT id FROM suscripciones WHERE negocio_id = :n)"),
    ("suscripciones", "negocio_id = :n"),
    ("operaciones_diarias", "negocio_id = :n"),
    ("tokens_recuperacion", "negocio_id = :n"),
    ("sesiones_usuario", "negocio_id = :n"),
    ("configuracion_negocio", "negocio_id = :n"),
    ("usuarios", "negocio_id = :n"),
    ("negocios", "id = :n"),
]


class EliminacionNoPermitida(Exception):
    pass


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


async def _cerrar_sesiones(db: AsyncSession, *condiciones) -> list[str]:
    """Marca las sesiones inactivas en Postgres y devuelve sus hashes (para
    revocarlas en Redis DESPUÉS del commit)."""
    hashes = (await db.execute(
        select(SesionUsuario.token_hash).where(SesionUsuario.activo == True, *condiciones)
    )).scalars().all()
    await db.execute(update(SesionUsuario).where(SesionUsuario.activo == True, *condiciones).values(activo=False))
    return list(hashes)


async def solicitar_eliminacion(db: AsyncSession, usuario: Usuario) -> dict:
    """Punto de entrada único (app y web). Decide según el rol del usuario."""
    if usuario.es_superadmin:
        raise EliminacionNoPermitida(
            "La cuenta de superadministrador de la plataforma no se elimina desde la app.")

    if usuario.es_admin:
        negocio = await db.get(Negocio, usuario.negocio_id)
        fecha = _ahora() + timedelta(days=DIAS_GRACIA)
        negocio.activo = False
        negocio.eliminacion_programada_para = fecha
        await db.execute(update(Usuario).where(Usuario.negocio_id == negocio.id).values(activo=False))
        hashes = await _cerrar_sesiones(db, SesionUsuario.negocio_id == negocio.id)
        await db.commit()
        await sesion_cache.revocar(hashes)
        logger.info("Eliminación programada del negocio %s para %s", negocio.id, fecha.date())
        return {"alcance": "negocio", "eliminacion_definitiva": fecha.isoformat(), "dias_gracia": DIAS_GRACIA}

    # Empleado: su cuenta se elimina ya (anonimizada; los registros del negocio quedan)
    uid = usuario.id
    usuario.activo = False
    usuario.nombre = "Usuario eliminado"
    usuario.email = f"eliminado-{uid}@eliminado.invalid"
    usuario.hashed_password = get_password_hash(secrets.token_urlsafe(32))
    hashes = await _cerrar_sesiones(db, SesionUsuario.usuario_id == uid)
    await db.commit()
    await sesion_cache.revocar(hashes)
    logger.info("Cuenta de empleado %s eliminada (anonimizada)", uid)
    return {"alcance": "usuario", "eliminacion_definitiva": _ahora().isoformat(), "dias_gracia": 0}


async def negocio_en_eliminacion(db: AsyncSession, negocio_id: UUID) -> Negocio | None:
    negocio = await db.get(Negocio, negocio_id)
    if negocio and negocio.eliminacion_programada_para and negocio.eliminacion_programada_para > _ahora():
        return negocio
    return None


async def cancelar_eliminacion(db: AsyncSession, usuario: Usuario) -> None:
    """Solo el dueño (admin) y solo dentro de los 30 días. Reactiva el negocio
    y SU usuario; a los empleados los reactiva él desde Administración."""
    if not usuario.es_admin:
        raise EliminacionNoPermitida("Solo el administrador del negocio puede cancelar la eliminación.")
    negocio = await negocio_en_eliminacion(db, usuario.negocio_id)
    if not negocio:
        raise EliminacionNoPermitida("Este negocio no tiene una eliminación pendiente que se pueda cancelar.")
    negocio.activo = True
    negocio.eliminacion_programada_para = None
    usuario.activo = True
    await db.commit()
    logger.info("Eliminación del negocio %s cancelada por su administrador", negocio.id)


async def purgar_negocios_vencidos(db: AsyncSession) -> int:
    """Borra físicamente los negocios cuyo plazo de gracia ya venció. Lo llama
    el cron diario. Cada negocio en su propia transacción: si uno falla, los
    demás siguen y el que falló se reintenta al día siguiente."""
    ids = (await db.execute(
        select(Negocio.id).where(Negocio.eliminacion_programada_para.is_not(None),
                                 Negocio.eliminacion_programada_para <= _ahora())
    )).scalars().all()
    purgados = 0
    for nid in ids:
        try:
            for sql in CONSERVAR_ANONIMIZADO.values():
                await db.execute(text(sql), {"n": nid})
            for tabla, condicion in ORDEN_PURGA:
                await db.execute(text(f"DELETE FROM {tabla} WHERE {condicion}"), {"n": nid})
            await db.commit()
            purgados += 1
            logger.info("Negocio %s purgado definitivamente", nid)
        except Exception:
            await db.rollback()
            logger.exception("Falló la purga del negocio %s; se reintentará mañana", nid)
    return purgados
