from fastapi import APIRouter, Depends
from app.api.v1.endpoints import auth, clientes, proveedores, suscripcion, reportes, negocio, admin, inventario, ventas, cron, cuenta, planes, compras, pagos_web
from app.middleware.suscripcion import bloquear_si_suscripcion_vencida

api_router = APIRouter(prefix="/api/v1")

# auth y suscripcion NUNCA llevan el bloqueo por plan vencido: login/me deben
# responder siempre (la app decide redirigir), y suscripcion.router es
# justamente el único camino que le queda a un negocio vencido para renovar.
# cron.router tampoco - son jobs internos sin sesión de usuario real.
# Todo el resto de la funcionalidad del negocio (clientes, proveedores,
# reportes, config, inventario, ventas) se bloquea entero cuando el plan
# está VENCIDA/CANCELADA (ver bloquear_si_suscripcion_vencida) - pedido
# explícito del usuario, no solo bloquear las escrituras.
_bloqueo = [Depends(bloquear_si_suscripcion_vencida)]

api_router.include_router(auth.router)
api_router.include_router(clientes.router, dependencies=_bloqueo)
api_router.include_router(proveedores.router, dependencies=_bloqueo)
api_router.include_router(compras.router, dependencies=_bloqueo)  # [v2.2]
api_router.include_router(suscripcion.router)
api_router.include_router(reportes.router, dependencies=_bloqueo)
api_router.include_router(negocio.router, dependencies=_bloqueo)
api_router.include_router(admin.router, dependencies=_bloqueo)
api_router.include_router(inventario.router, dependencies=_bloqueo)
api_router.include_router(ventas.router, dependencies=_bloqueo)
api_router.include_router(cron.router)
# [v2] Eliminación de cuenta (Google Play): sin bloqueo por plan vencido
api_router.include_router(cuenta.router)
# [v2.1] planes, cuentas Culqi, modelos IA y consumo (sin bloqueo por plan vencido:
# el superadmin y el consumo de voz deben responder siempre)
api_router.include_router(planes.router)
# [v2.3] Pago del plan fuera de la app (página /pagar de la landing + webhook de Culqi): público, sin bloqueo
api_router.include_router(pagos_web.router)
