"""
Middleware que verifica límites de suscripción antes de operaciones críticas.
Se usa como dependencia en los endpoints que crean movimientos.
"""
from datetime import date
from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.db.base import get_db
from app.models.suscripcion import Suscripcion, OperacionDiaria, EstadoSuscripcion
from app.models.usuario import Usuario
from app.api.v1.deps import get_current_usuario


async def verificar_limite_operacion(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
) -> None:
    """
    Dependencia que bloquea operaciones si:
    - Trial vencido (días superados)
    - Trial activo pero límite diario alcanzado
    - Suscripción vencida
    """
    negocio_id = current_user.negocio_id
    hoy = date.today()

    result = await db.execute(
        select(Suscripcion).where(Suscripcion.negocio_id == negocio_id)
    )
    suscripcion = result.scalar_one_or_none()

    if not suscripcion:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sin suscripción activa")

    if suscripcion.estado == EstadoSuscripcion.CANCELADA:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Suscripción cancelada")

    if suscripcion.estado == EstadoSuscripcion.VENCIDA:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Suscripción vencida. Renueva tu plan para continuar."
        )

    if suscripcion.estado == EstadoSuscripcion.TRIAL:
        # Verificar días de trial
        dias_transcurridos = (hoy - suscripcion.trial_inicio).days
        if dias_transcurridos >= suscripcion.trial_dias:
            suscripcion.estado = EstadoSuscripcion.VENCIDA
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=f"Tu período de prueba de {suscripcion.trial_dias} días ha finalizado."
            )

        # Verificar operaciones del día
        result = await db.execute(
            select(OperacionDiaria).where(
                OperacionDiaria.negocio_id == negocio_id,
                OperacionDiaria.fecha == hoy,
            )
        )
        ops_hoy = result.scalar_one_or_none()
        cantidad_hoy = ops_hoy.cantidad if ops_hoy else 0

        if cantidad_hoy >= suscripcion.trial_ops_por_dia:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Límite diario de {suscripcion.trial_ops_por_dia} operaciones alcanzado en prueba gratuita."
            )

    # Verificar vencimiento plan pago
    if suscripcion.estado == EstadoSuscripcion.ACTIVA and suscripcion.fecha_vencimiento:
        if hoy > suscripcion.fecha_vencimiento:
            suscripcion.estado = EstadoSuscripcion.VENCIDA
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="Tu suscripción ha vencido. Renueva para continuar."
            )


async def registrar_operacion(negocio_id, db: AsyncSession):
    """Incrementa el contador diario de operaciones."""
    hoy = date.today()
    result = await db.execute(
        select(OperacionDiaria).where(
            OperacionDiaria.negocio_id == negocio_id,
            OperacionDiaria.fecha == hoy,
        )
    )
    ops = result.scalar_one_or_none()
    if ops:
        ops.cantidad += 1
    else:
        db.add(OperacionDiaria(negocio_id=negocio_id, fecha=hoy, cantidad=1))
    await db.commit()
