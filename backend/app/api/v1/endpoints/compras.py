"""[v2.2] Compras a proveedores y cuentas por pagar.

Registro de comprobantes (formulario, Excel, voz, XML, foto/PDF), pagos,
estado de cuenta por proveedor, alertas de vencimiento y equivalencias de
productos. La lógica vive en app/services/compras_service.py.
"""
import io
from datetime import date
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_usuario
from app.db.base import get_db
from app.middleware.suscripcion import registrar_operacion, verificar_limite_operacion
from app.models.proveedor import MovimientoProveedor, ProductoProveedor, Proveedor, TipoMovimientoProveedor
from app.models.usuario import Usuario
from app.models.inventario import Producto
from app.schemas.compras import (AgregarLineas, AsociarLinea, BorradorCompra, CompraCreate, CompraResponse,
                                 ConfigCompras, CostoProveedor, CuentasPorPagar, EstadoCuenta,
                                 EstadoInventarioRequest, LoteCompras, PagoCreate, PagoResponse, Pendientes,
                                 PrevisualizacionExcel, ResultadoLote, ServicioDocumentos)
from app.schemas.proveedor import VozRequest
from app.services import compras_excel, compras_ia, compras_service as svc, paises
from app.services.realtime_service import notificar_negocio

router = APIRouter(prefix="/compras", tags=["Compras"])


async def _avisar(usuario, proveedor_id) -> None:
    await notificar_negocio(usuario.negocio_id, "movimiento_proveedor_creado", {"proveedor_id": str(proveedor_id)})


def _solo_admin(u: Usuario, accion: str) -> None:
    if not u.es_admin:
        raise HTTPException(403, f"Solo el administrador del negocio puede {accion}")


async def _admin(u: Usuario = Depends(get_current_usuario)) -> None:
    """[v2.2] Todo lo de compras y proveedores lo maneja el administrador del negocio."""
    if not u.es_admin:
        raise HTTPException(403, "Solo el administrador del negocio puede ver y registrar compras y pagos a proveedores")


ADMIN = [Depends(_admin)]


@router.get("/catalogos")
async def catalogos(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """Tipos de comprobante, impuesto, moneda y medios de pago del país del negocio."""
    return paises.catalogo(await svc.pais_negocio(db, u.negocio_id))


@router.get("", response_model=list[CompraResponse], dependencies=ADMIN)
async def listar(proveedor_id: Optional[UUID] = None, estado: Optional[str] = Query(None, pattern="^(PENDIENTE|PARCIAL|VENCIDA|PAGADA|POR_PAGAR)$"),
                 desde: Optional[date] = None, hasta: Optional[date] = None, limite: int = 100,
                 inventario: Optional[str] = Query(None, pattern="^(COMPLETO|PENDIENTE|NO_APLICA)$"),
                 u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    return await svc.listar_compras(db, u.negocio_id, proveedor_id, estado, desde, hasta, limite, inventario)


@router.post("", response_model=CompraResponse, status_code=201, dependencies=[*ADMIN, Depends(verificar_limite_operacion)])
async def registrar(data: CompraCreate, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    compra = await svc.registrar_compra(db, u, data)
    await registrar_operacion(u.negocio_id, db)
    await _avisar(u, compra.proveedor_id)
    return await svc.compra_response(db, await svc.obtener_compra(db, u.negocio_id, compra.id))


@router.post("/lote", response_model=ResultadoLote, dependencies=ADMIN)
async def registrar_lote(data: LoteCompras, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """Confirmación de un Excel: cada comprobante va en su propia transacción; los ya
    registrados se omiten (subir el mismo archivo dos veces no duplica)."""
    if len(data.compras) + len(data.pagos) > 2000:
        raise HTTPException(413, "Máximo 2000 filas por carga")
    creadas, pagos, omitidas, errores = 0, 0, [], []
    proveedores = set()
    for i, c in enumerate(data.compras, 1):
        etiqueta = f"{(c.proveedor.nombre if c.proveedor else '')} {c.serie or ''}-{c.numero or ''}".strip()
        try:
            compra = await svc.registrar_compra(db, u, c)
            creadas += 1
            proveedores.add(compra.proveedor_id)
        except HTTPException as e:
            await db.rollback()
            await db.refresh(u)  # el rollback expira al usuario de la sesión
            (omitidas if e.status_code == 409 else errores).append(f"Comprobante {i} ({etiqueta}): {e.detail}")
    pais = await svc.pais_negocio(db, u.negocio_id)
    for i, p in enumerate(data.pagos, 1):
        try:
            prov_id = p.proveedor_id
            if not prov_id and p.proveedor:
                prov = await svc.buscar_proveedor(db, u.negocio_id, pais, p.proveedor.ruc, p.proveedor.nombre)
                prov_id = prov.id if prov else None
            if not prov_id:
                raise HTTPException(422, "Proveedor no encontrado")
            compra_id = None
            serie, numero = svc.normalizar_serie_numero(p.serie, p.numero)
            if numero:
                compra_id = (await db.execute(select(MovimientoProveedor.id).where(
                    MovimientoProveedor.proveedor_id == prov_id, MovimientoProveedor.tipo == TipoMovimientoProveedor.COMPRA,
                    MovimientoProveedor.numero == numero, MovimientoProveedor.eliminado == False,  # noqa: E712
                    *([MovimientoProveedor.serie == serie] if serie else [])).limit(1))).scalar_one_or_none()
            await svc.registrar_pago(db, u, PagoCreate(proveedor_id=prov_id, monto=p.monto, fecha=p.fecha,
                                                       medio_pago=p.medio_pago, numero_operacion=p.numero_operacion,
                                                       compra_id=compra_id, descripcion=p.descripcion))
            pagos += 1
            proveedores.add(prov_id)
        except HTTPException as e:
            await db.rollback()
            await db.refresh(u)
            errores.append(f"Pago {i}: {e.detail}")
    for pid in proveedores:
        await _avisar(u, pid)
    return ResultadoLote(creadas=creadas, pagos=pagos, omitidas=omitidas, errores=errores)


@router.get("/pendientes", response_model=Pendientes, dependencies=ADMIN)
async def pendientes(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """Contadores de la tarjeta "Pendientes": compras sin productos, productos sin precio y pagos."""
    return await svc.pendientes(db, u.negocio_id)


@router.get("/configuracion", response_model=ConfigCompras, dependencies=ADMIN)
async def leer_configuracion(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    return await svc.config_compras(db, u.negocio_id)


@router.put("/configuracion", response_model=ConfigCompras, dependencies=ADMIN)
async def guardar_configuracion(data: ConfigCompras, u: Usuario = Depends(get_current_usuario),
                                db: AsyncSession = Depends(get_db)):
    from app.models.configuracion import ConfiguracionNegocio
    c = (await db.execute(select(ConfiguracionNegocio).where(
        ConfiguracionNegocio.negocio_id == u.negocio_id))).scalar_one_or_none()
    if c is None:
        c = ConfiguracionNegocio(negocio_id=u.negocio_id)
        db.add(c)
    c.compras_alerta_perdida, c.compras_productos_nuevos, c.compras_pedir_precio = (
        data.alerta_perdida, data.productos_nuevos, data.pedir_precio)
    await db.commit()
    return data


@router.get("/cuentas-por-pagar", response_model=CuentasPorPagar, dependencies=ADMIN)
async def cuentas_por_pagar(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    return await svc.cuentas_por_pagar(db, u.negocio_id)


@router.get("/estado-cuenta/{proveedor_id}", response_model=EstadoCuenta, dependencies=ADMIN)
async def estado_cuenta(proveedor_id: UUID, desde: Optional[date] = None, hasta: Optional[date] = None,
                        formato: str = Query("json", pattern="^(json|xlsx)$"),
                        u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    ec = await svc.estado_cuenta(db, u.negocio_id, proveedor_id, desde, hasta)
    if formato == "json":
        return ec
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Estado de cuenta"
    ws.append([f"Estado de cuenta — {ec.proveedor_nombre}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"{ec.etiqueta_id}: {ec.proveedor_ruc or '-'}", f"Moneda: {ec.moneda}",
               f"Del {ec.desde.strftime('%d/%m/%Y') if ec.desde else 'inicio'} al "
               f"{ec.hasta.strftime('%d/%m/%Y') if ec.hasta else 'hoy'}"])
    ws.append([])
    ws.append(["Fecha", "Documento", "Detalle", "Compra (debe)", "Pago (haber)", "Saldo", "Estado", "Registrado"])
    for c in ws[4]:
        c.font = Font(bold=True)
    ws.append(["", "Saldo inicial", "", "", "", ec.saldo_inicial, "", ""])
    for m in ec.movimientos:
        ws.append([m.fecha, m.documento, m.detalle or "", m.cargo or None, m.abono or None, m.saldo,
                   (m.estado or "").title(), m.registrado.replace(tzinfo=None)])
    ws.append(["", "Totales", "", ec.total_compras, ec.total_pagos, ec.saldo_final, "", ""])
    for col, w in zip("ABCDEFGH", (12, 30, 30, 15, 15, 15, 12, 20)):
        ws.column_dimensions[col].width = w
    for fila in ws.iter_rows(min_row=5):
        fila[0].number_format = "DD/MM/YYYY"
        fila[7].number_format = "DD/MM/YYYY HH:MM"
        for c in fila[3:6]:
            c.number_format = "#,##0.00"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": 'attachment; filename="estado_de_cuenta.xlsx"'})


# ── Excel ────────────────────────────────────────────────────────────────────

@router.get("/plantilla-excel", dependencies=ADMIN)
async def plantilla_excel(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    contenido = compras_excel.plantilla(await svc.pais_negocio(db, u.negocio_id))
    return StreamingResponse(io.BytesIO(contenido),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": 'attachment; filename="plantilla_compras_caseritoai.xlsx"'})


@router.post("/importar-excel", response_model=PrevisualizacionExcel, dependencies=ADMIN)
async def importar_excel(archivo: UploadFile = File(...), u: Usuario = Depends(get_current_usuario),
                         db: AsyncSession = Depends(get_db)):
    """Solo previsualiza: la app muestra lo leído y confirma con POST /compras/lote."""
    if not (archivo.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(400, "Sube la plantilla en formato .xlsx")
    contenido = await archivo.read()
    if len(contenido) > 5 * 1024 * 1024:
        raise HTTPException(413, "El archivo supera 5 MB")
    return await compras_excel.previsualizar(db, u, contenido)


# ── Voz y documentos ─────────────────────────────────────────────────────────

class VozCompraRequest(VozRequest):
    proveedor_id: Optional[UUID] = None      # [v2.2] proveedor ya elegido: mejora el reconocimiento


@router.post("/voz/interpretar", response_model=BorradorCompra, dependencies=ADMIN)
async def voz(data: VozCompraRequest, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    if not (data.audio_base64 or data.texto):
        raise HTTPException(422, "Envía el audio o el texto")
    proveedor_id = None
    if data.proveedor_id:
        proveedor_id = (await db.execute(select(Proveedor.id).where(
            Proveedor.id == data.proveedor_id, Proveedor.negocio_id == u.negocio_id))).scalar_one_or_none()
    try:
        return await compras_ia.interpretar_voz(db, u, data.audio_base64, data.texto, proveedor_id)
    except HTTPException:
        raise
    except Exception as e:
        from app.services.planes_service import VozAgotada
        if isinstance(e, VozAgotada):
            raise
        from app.services.voz_service import error_voz_http
        raise error_voz_http(e) from None


@router.get("/documentos/servicio", response_model=ServicioDocumentos, dependencies=ADMIN)
async def servicio_documentos(u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    return await compras_ia.estado_servicio(db, u.negocio_id)


class SolicitudServicio(BaseModel):
    mensaje: Optional[str] = None


@router.post("/documentos/solicitar", response_model=ServicioDocumentos, dependencies=ADMIN)
async def solicitar_documentos(data: SolicitudServicio, u: Usuario = Depends(get_current_usuario),
                               db: AsyncSession = Depends(get_db)):
    _solo_admin(u, "solicitar servicios adicionales")
    return await compras_ia.solicitar_servicio(db, u, data.mensaje)


@router.post("/documentos/leer", response_model=BorradorCompra, dependencies=ADMIN)
async def leer_documento(archivo: UploadFile = File(...), proveedor_id: Optional[UUID] = Form(None),
                         u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    contenido = await archivo.read(compras_ia.MAX_BYTES + 1)
    b = await compras_ia.leer_documento(db, u, contenido, archivo.filename or "", archivo.content_type)
    if proveedor_id and not b.proveedor_id:
        b.proveedor_id = proveedor_id
        b = await svc.completar_borrador(db, u, b)
    return b


@router.post("/borrador", response_model=BorradorCompra, dependencies=ADMIN)
async def revisar_borrador(data: BorradorCompra, u: Usuario = Depends(get_current_usuario),
                           db: AsyncSession = Depends(get_db)):
    """Vuelve a reconocer proveedor y productos (p. ej. tras cambiar el proveedor en el formulario)."""
    data.avisos = []
    return await svc.completar_borrador(db, u, data)


@router.get("/productos/{producto_id}/ultima-compra", dependencies=ADMIN)
async def ultima_compra(producto_id: UUID, proveedor_id: Optional[UUID] = None,
                        u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """[v2.2] Para llenar solo la línea de compra: datos del producto y de su última compra."""
    p = (await db.execute(select(Producto).where(Producto.id == producto_id,
                                                 Producto.negocio_id == u.negocio_id))).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Producto no encontrado")
    return {
        "producto": {"id": str(p.id), "nombre": p.nombre, "codigo": p.codigo, "unidad_venta": p.unidad_venta.value,
                     "unidad_compra": p.unidad_compra.value, "factor_conversion": float(p.factor_conversion or 1),
                     "precio_venta": float(p.precio_venta or 0), "precio_pendiente": bool(p.precio_pendiente),
                     "costo_promedio": float(p.costo_promedio or 0), "stock_actual": float(p.stock_actual or 0)},
        "ultima": await svc.ultima_compra_producto(db, u.negocio_id, p.id, proveedor_id),
    }


@router.get("/productos/{producto_id}/proveedores", response_model=list[CostoProveedor], dependencies=ADMIN)
async def costos_por_proveedor(producto_id: UUID, u: Usuario = Depends(get_current_usuario),
                               db: AsyncSession = Depends(get_db)):
    filas = (await db.execute(select(ProductoProveedor, Proveedor.nombre).join(
        Proveedor, Proveedor.id == ProductoProveedor.proveedor_id).where(
        ProductoProveedor.negocio_id == u.negocio_id, ProductoProveedor.producto_id == producto_id)
        .order_by(ProductoProveedor.ultimo_costo.asc().nulls_last()))).all()
    out = [CostoProveedor(proveedor_id=e.proveedor_id, proveedor_nombre=n, codigo_proveedor=e.codigo_proveedor,
                          ultimo_costo=float(e.ultimo_costo) if e.ultimo_costo is not None else None,
                          ultima_compra=e.ultima_compra) for e, n in filas]
    if len(out) > 1 and out[0].ultimo_costo is not None:
        out[0].mas_barato = True
    return out


# ── Pagos ────────────────────────────────────────────────────────────────────

@router.post("/pagos", response_model=PagoResponse, status_code=201, dependencies=ADMIN)
async def registrar_pago(data: PagoCreate, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    pago = await svc.registrar_pago(db, u, data)
    await _avisar(u, pago.proveedor_id)
    return await svc.pago_response(db, pago)


@router.delete("/pagos/{pago_id}", status_code=204, dependencies=ADMIN)
async def eliminar_pago(pago_id: UUID, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    _solo_admin(u, "eliminar pagos")
    pago = (await db.execute(select(MovimientoProveedor).where(
        MovimientoProveedor.id == pago_id, MovimientoProveedor.negocio_id == u.negocio_id,
        MovimientoProveedor.tipo == TipoMovimientoProveedor.PAGO, MovimientoProveedor.eliminado == False))).scalar_one_or_none()  # noqa: E712
    if not pago:
        raise HTTPException(404, "Pago no encontrado")
    proveedor_id = pago.proveedor_id
    await svc.eliminar_movimiento(db, u, pago)
    await db.commit()
    await _avisar(u, proveedor_id)


@router.get("/comprobante-existe", dependencies=ADMIN)
async def comprobante_existe(proveedor_id: UUID, numero: str, serie: Optional[str] = None,
                             u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """[v2.2] Para avisar mientras se escribe: ¿este proveedor ya tiene esa serie-número?"""
    prov = (await db.execute(select(Proveedor.id).where(Proveedor.id == proveedor_id,
                                                        Proveedor.negocio_id == u.negocio_id))).scalar_one_or_none()
    ya = await svc.comprobante_existente(db, prov, serie, numero) if prov else None
    if not ya:
        return {"existe": False}
    return {"existe": True, "compra_id": str(ya.id), "comprobante": svc.texto_comprobante(ya),
            "tipo_comprobante": ya.tipo_comprobante, "fecha_emision": ya.fecha_emision.isoformat() if ya.fecha_emision else None,
            "total": float(ya.monto)}


# ── Una compra ───────────────────────────────────────────────────────────────

@router.get("/{compra_id}", response_model=CompraResponse, dependencies=ADMIN)
async def obtener(compra_id: UUID, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    return await svc.compra_response(db, await svc.obtener_compra(db, u.negocio_id, compra_id))


@router.get("/{compra_id}/anulacion", dependencies=ADMIN)
async def vista_anulacion(compra_id: UUID, u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """[v2.2] Antes de anular: stock que sale, deuda que se cancela y dinero a recuperar."""
    _solo_admin(u, "anular compras")
    return await svc.resumen_anulacion(db, u, await svc.obtener_compra(db, u.negocio_id, compra_id))


@router.delete("/{compra_id}", dependencies=ADMIN)
async def eliminar(compra_id: UUID, reembolso: Literal["DEVUELTO", "DESCONTAR"] = "DEVUELTO",
                   u: Usuario = Depends(get_current_usuario), db: AsyncSession = Depends(get_db)):
    """Anula la compra. Si ya estaba pagada (todo o parte): DEVUELTO = el proveedor devuelve
    el dinero · DESCONTAR = se descuenta de lo que se le debe por otras compras."""
    _solo_admin(u, "anular compras")
    compra = await svc.obtener_compra(db, u.negocio_id, compra_id)
    proveedor_id = compra.proveedor_id
    r = await svc.anular_compra(db, u, compra, None, reembolso)
    await db.commit()
    await _avisar(u, proveedor_id)
    return r


@router.patch("/{compra_id}/lineas/{linea_id}", response_model=CompraResponse, dependencies=ADMIN)
async def asociar_linea(compra_id: UUID, linea_id: UUID, data: AsociarLinea, u: Usuario = Depends(get_current_usuario),
                        db: AsyncSession = Depends(get_db)):
    """Resolver una línea pendiente: su producto, producto nuevo, ya lo ingresé o no es mercadería."""
    await svc.resolver_linea(db, u, compra_id, linea_id, data.destino, data.producto_id, data.factor,
                             data.precio_venta, data.nombre_producto)
    return await svc.compra_response(db, await svc.obtener_compra(db, u.negocio_id, compra_id))


@router.post("/{compra_id}/lineas", response_model=CompraResponse, dependencies=ADMIN)
async def agregar_lineas(compra_id: UUID, data: AgregarLineas, u: Usuario = Depends(get_current_usuario),
                         db: AsyncSession = Depends(get_db)):
    """Completar una compra registrada solo con el monto: sus productos entran al inventario."""
    await svc.agregar_lineas(db, u, compra_id, data.lineas)
    c = await svc.obtener_compra(db, u.negocio_id, compra_id)
    await _avisar(u, c.proveedor_id)
    return await svc.compra_response(db, c)


@router.patch("/{compra_id}/inventario", response_model=CompraResponse, dependencies=ADMIN)
async def estado_inventario(compra_id: UUID, data: EstadoInventarioRequest, u: Usuario = Depends(get_current_usuario),
                            db: AsyncSession = Depends(get_db)):
    """"No lleva productos" (flete, servicio…): sale de la bandeja de compras sin productos."""
    await svc.marcar_estado_inventario(db, u, compra_id, data.estado)
    return await svc.compra_response(db, await svc.obtener_compra(db, u.negocio_id, compra_id))
