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
        # Verificar días de trial ([v2.2] antes, el premio de días extra si ya lo ganó)
        from app.services import planes_service as _ps
        if await _ps.revisar_prueba(db, suscripcion, hoy):
            suscripcion.estado = EstadoSuscripcion.VENCIDA
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=f"Tu período de prueba de {suscripcion.trial_dias} días ha finalizado."
            )

        # [v2.1] Prueba gratuita con el plan COMPLETO (configuracion_sistema.trial_plan_id):
        # sin tope de operaciones por día; solo se corta al terminar los días de prueba.
        from app.services import planes_service
        if await planes_service.max_dispositivos_trial(db) is not None:
            return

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


async def bloquear_si_suscripcion_vencida(
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
) -> None:
    """
    Dependencia de ROUTER COMPLETO (ver router.py: se agrega con
    `dependencies=[Depends(...)]` a cada include_router de negocio, no
    endpoint por endpoint) que bloquea CUALQUIER uso de la funcionalidad de
    la app - lecturas incluidas, no solo las operaciones que crean
    movimientos - cuando la suscripción del negocio está VENCIDA o
    CANCELADA.

    Pedido explícito del usuario: "cuando el plan free venció, todavía debe
    permitir el ingreso [login], pero todas las funcionalidades del
    servicio deben estar bloqueadas, no debe permitir hacer nada excepto
    permitir la suscripción". Antes el único bloqueo vivía en
    verificar_limite_operacion(), aplicado solo a los endpoints que
    escriben movimientos (fiados, pagos, compras) - dejaba sin cubrir listar
    clientes/proveedores, generar reportes, tocar configuración del
    negocio, etc. Esta dependencia cierra esa brecha bloqueando el router
    entero de una vez.

    NO se agrega a: auth.router (login/me deben responder siempre, es la
    app quien decide redirigir), suscripcion.router (estado/planes/pagar/
    cancelar/solicitar-contacto son justamente el único camino de salida
    que le queda al negocio), ni cron.router (jobs internos sin sesión de
    usuario real).

    El desarrollador (es_superadmin) nunca se bloquea acá - necesita acceso
    completo a la plataforma sin depender del estado de su propio plan
    (que ni siquiera tiene sentido de negocio para su cuenta).
    """
    if current_user.es_superadmin:
        return

    result = await db.execute(
        select(Suscripcion).where(Suscripcion.negocio_id == current_user.negocio_id)
    )
    suscripcion = result.scalar_one_or_none()
    estado = suscripcion.estado if suscripcion else None
    # [v2.1] El vencimiento se aplica EN EL MOMENTO: antes solo se miraba el
    # estado guardado, que pasaba a VENCIDA recién al iniciar sesión, en
    # /auth/me o en el job diario; mientras tanto (app abierta) los reportes
    # y la voz seguían respondiendo tras terminar la prueba.
    hoy = date.today()
    if suscripcion is not None:
        from app.services import planes_service as _ps
        vencio_prueba = (estado == EstadoSuscripcion.TRIAL and await _ps.revisar_prueba(db, suscripcion, hoy))
        if estado == EstadoSuscripcion.TRIAL and not vencio_prueba and db.is_modified(suscripcion):
            await db.commit()                                   # se acaba de ganar el premio
        vencio_plan = (estado == EstadoSuscripcion.ACTIVA and suscripcion.fecha_vencimiento is not None
                       and hoy > suscripcion.fecha_vencimiento)
        if vencio_prueba or vencio_plan:
            suscripcion.estado = EstadoSuscripcion.VENCIDA
            await db.commit()
            estado = EstadoSuscripcion.VENCIDA
    if estado in (EstadoSuscripcion.VENCIDA, EstadoSuscripcion.CANCELADA):
        raise HTTPException(
            status_code=402,
            detail=(
                "Tu plan venció. Renueva tu suscripción para volver a usar "
                "CaseritoAI — tus datos siguen guardados sin ningún cambio."
            ),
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
