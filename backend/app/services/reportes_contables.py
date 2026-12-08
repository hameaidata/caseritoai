"""
[v2.1] Reportes contables — punto de entrada.

GET /api/v1/reportes/contables/{tipo}?anio=2026&mes=11&formato=pdf|excel

  tipo: resultados | ventas | cobrar | inventario | compras
Datos: reportes_contables_datos.py · Formato: reportes_contables_formato.py
"""
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import reportes_contables_datos as D
from app.services import reportes_contables_formato as F

TIPOS = {
    # tipo: (nombre de archivo, cálculo, pdf, excel)
    "resultados": ("estado-de-resultados", D.estado_resultados, F.pdf_resultados, F.xlsx_resultados),
    "ventas": ("registro-de-ventas", None, F.pdf_registro_ventas, F.xlsx_registro_ventas),
    "cobrar": ("cuentas-por-cobrar", D.cuentas_por_cobrar, F.pdf_cuentas_por_cobrar, F.xlsx_cuentas_por_cobrar),
    "inventario": ("inventario-valorizado", D.inventario_valorizado, F.pdf_inventario, F.xlsx_inventario),
    "compras": ("registro-de-compras", D.registro_compras, F.pdf_registro_compras, F.xlsx_registro_compras),
}


async def generar(tipo: str, negocio_id: UUID, anio: int, mes: int, formato: str, db: AsyncSession) -> tuple[bytes, str]:
    """Devuelve (contenido, nombre_de_archivo). ValueError si el período no es válido."""
    nombre, calcular, pdf, xlsx = TIPOS[tipo]
    per = D.Periodo(anio, mes)
    cab = await D.cabecera(negocio_id, db)
    if tipo == "ventas":
        datos = await D.registro_ventas(negocio_id, per, db, cab["desagrega_igv"])
    else:
        datos = await calcular(negocio_id, per, db)
    contenido = pdf(cab, per, datos) if formato == "pdf" else xlsx(cab, per, datos)
    ext = "pdf" if formato == "pdf" else "xlsx"
    return contenido, f"{nombre}-{anio}-{mes:02d}.{ext}"
