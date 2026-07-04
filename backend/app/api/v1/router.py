from fastapi import APIRouter
from app.api.v1.endpoints import auth, clientes, proveedores, suscripcion, reportes, negocio, admin, inventario, ventas, cron

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(clientes.router)
api_router.include_router(proveedores.router)
api_router.include_router(suscripcion.router)
api_router.include_router(reportes.router)
api_router.include_router(negocio.router)
api_router.include_router(admin.router)
api_router.include_router(inventario.router)
api_router.include_router(ventas.router)
api_router.include_router(cron.router)
