from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Literal

from app.db.base import get_db
from app.models.usuario import Usuario
from app.api.v1.deps import get_current_usuario
from app.services.reporte_service import generar_reporte_general, GENERADORES_DASHBOARD

router = APIRouter(prefix="/reportes", tags=["Reportes"])


def _solo_admin(current_user: Usuario):
    # Mismo criterio que admin.py: es_admin es "administrador de SU negocio"
    # (el dueño de la bodega/tienda, no el superadmin de la plataforma).
    # Pedido explícito: solo el admin de cada negocio ve sus reportes —
    # empleados/vendedores del mismo negocio no. current_user.negocio_id ya
    # aisla los datos por negocio en cada query de reporte_service.py, así
    # que esto solo agrega la restricción de ROL encima de esa restricción
    # de TENANT que ya existía.
    if not current_user.es_admin:
        raise HTTPException(status_code=403, detail="Solo el administrador del negocio puede ver los reportes")


@router.get("/general")
async def reporte_general(
    periodo: Literal["hoy", "semana", "mes"] = Query("mes"),
    formato: Literal["pdf", "excel"] = Query("pdf"),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    _solo_admin(current_user)
    data = await generar_reporte_general(current_user.negocio_id, periodo, db, formato)
    if formato == "pdf":
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=reporte_{periodo}.pdf"},
        )
    else:
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=reporte_{periodo}.xlsx"},
        )


# ── Dashboards de la pestaña Reportes: Resumen / Fiados / Inventario / Resultados ──
# Endpoint nuevo y aditivo — no modifica /reportes/general de arriba. Cada
# "tipo" tiene su propio calculador en reporte_service.GENERADORES_DASHBOARD,
# todos calculan en vivo y aceptan periodo (dia/semana/mes) y formato
# (json para la vista en la app, pdf/excel para descarga).
@router.get("/dashboard/{tipo}")
async def reporte_dashboard(
    tipo: Literal["resumen", "fiados", "inventario", "resultados"],
    periodo: Literal["hoy", "semana", "mes"] = Query("hoy"),
    formato: Literal["json", "pdf", "excel"] = Query("json"),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
    _solo_admin(current_user)
    generador = GENERADORES_DASHBOARD.get(tipo)
    if not generador:
        raise HTTPException(status_code=404, detail="Tipo de reporte no encontrado")

    data = await generador(current_user.negocio_id, periodo, db, formato)

    if formato == "pdf":
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=reporte_{tipo}_{periodo}.pdf"},
        )
    if formato == "excel":
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=reporte_{tipo}_{periodo}.xlsx"},
        )
    return data
