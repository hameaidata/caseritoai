from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Literal

from app.db.base import get_db
from app.models.usuario import Usuario
from app.api.v1.deps import get_current_usuario
from app.services.reporte_service import generar_reporte_general

router = APIRouter(prefix="/reportes", tags=["Reportes"])


@router.get("/general")
async def reporte_general(
    periodo: Literal["hoy", "semana", "mes"] = Query("mes"),
    formato: Literal["pdf", "excel"] = Query("pdf"),
    current_user: Usuario = Depends(get_current_usuario),
    db: AsyncSession = Depends(get_db),
):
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
