"""[v2.2] Productos duplicados: detectarlos y fusionarlos en uno solo.

Un grupo de duplicados son productos activos del negocio con el mismo código ("00001",
"1" y 1.0 cuentan igual) o, si no tienen código, con el mismo nombre (sin tildes ni
mayúsculas). Fusionar deja UN producto con la suma del stock y mueve a él todo el
historial (ventas, fiados, kárdex, compras, precios, apodos de voz); los demás quedan
desactivados. Todo en una transacción: si algo falla, no cambia nada.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, select, update

from app.models.cliente import MovimientoCliente
from app.models.inventario import AliasProducto, HistorialPrecio, MovimientoKardex, Producto, TipoKardex
from app.models.proveedor import DetalleCompra, ProductoProveedor
from app.models.reporte import ReporteProductoResumen
from app.models.venta import DetalleVenta
from app.services.compras_service import _norm
from app.services.inventario_excel_service import clave_codigo


def _f(x) -> float:
    return float(x or 0)


async def grupos_duplicados(db, negocio_id: UUID) -> list[dict]:
    prods = (await db.execute(select(Producto).where(
        Producto.negocio_id == negocio_id, Producto.activo == True)  # noqa: E712
        .order_by(Producto.created_at))).scalars().all()
    # Unión por código o, sin código, por nombre normalizado
    padre = {p.id: p.id for p in prods}

    def raiz(x):
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    vistos: dict[str, UUID] = {}
    for p in prods:
        clave = f"c:{clave_codigo(p.codigo)}" if clave_codigo(p.codigo) else f"n:{_norm(p.nombre)}"
        if clave in vistos:
            padre[raiz(p.id)] = raiz(vistos[clave])
        else:
            vistos[clave] = p.id
    grupos: dict[UUID, list[Producto]] = {}
    for p in prods:
        grupos.setdefault(raiz(p.id), []).append(p)

    salida = []
    for miembros in grupos.values():
        if len(miembros) < 2:
            continue
        codigos = {clave_codigo(p.codigo) for p in miembros if p.codigo}
        salida.append({
            "motivo": "mismo código" if codigos else "mismo nombre",
            "codigo": next((p.codigo for p in miembros if p.codigo), None),
            "stock_total": round(sum(_f(p.stock_actual) for p in miembros), 3),
            "productos": [{
                "id": str(p.id), "nombre": p.nombre, "codigo": p.codigo,
                "stock_actual": _f(p.stock_actual), "precio_venta": _f(p.precio_venta),
                "costo_promedio": _f(p.costo_promedio),
                "creado": p.created_at.isoformat() if p.created_at else None,
            } for p in miembros],
        })
    return sorted(salida, key=lambda g: g["productos"][0]["nombre"].lower())


async def fusionar(db, negocio_id: UUID, usuario_id: UUID, conservar_id: UUID,
                   fusionar_ids: list[UUID], nombre: str | None = None) -> Producto:
    ids = [i for i in dict.fromkeys(fusionar_ids) if i != conservar_id]
    if not ids:
        raise HTTPException(400, "Elige al menos un producto para fusionar")
    prods = (await db.execute(select(Producto).where(
        Producto.negocio_id == negocio_id, Producto.id.in_([conservar_id, *ids]),
        Producto.activo == True).with_for_update())).scalars().all()  # noqa: E712
    por_id = {p.id: p for p in prods}
    if conservar_id not in por_id or any(i not in por_id for i in ids):
        raise HTTPException(404, "Algún producto no existe, ya fue fusionado o no es de tu negocio")
    destino = por_id[conservar_id]
    otros = [por_id[i] for i in ids]

    # Stock sumado y costo promedio ponderado por el stock positivo de cada uno
    stock_destino = _f(destino.stock_actual)
    total = stock_destino + sum(_f(p.stock_actual) for p in otros)
    peso = sum(max(_f(p.stock_actual), 0) for p in [destino, *otros])
    if peso > 0:
        destino.costo_promedio = round(sum(max(_f(p.stock_actual), 0) * _f(p.costo_promedio)
                                           for p in [destino, *otros]) / peso, 4)
    if _f(destino.precio_venta) <= 0:
        precio = max((_f(p.precio_venta) for p in otros), default=0)
        if precio > 0:
            destino.precio_venta = precio
            destino.precio_pendiente = False
    if not destino.codigo:
        destino.codigo = next((p.codigo for p in otros if p.codigo), None)
    if nombre and nombre.strip():
        destino.nombre = nombre.strip()[:200]

    # Todo el historial pasa al producto que se conserva
    for modelo in (DetalleVenta, MovimientoCliente, MovimientoKardex, DetalleCompra, HistorialPrecio, AliasProducto):
        await db.execute(update(modelo).where(modelo.producto_id.in_(ids)).values(producto_id=destino.id))
    # Equivalencias con proveedores: única por (proveedor, producto)
    ya = set((await db.execute(select(ProductoProveedor.proveedor_id).where(
        ProductoProveedor.producto_id == destino.id))).scalars().all())
    for pp in (await db.execute(select(ProductoProveedor).where(ProductoProveedor.producto_id.in_(ids)))).scalars().all():
        if pp.proveedor_id in ya:
            await db.delete(pp)
        else:
            pp.producto_id = destino.id
            ya.add(pp.proveedor_id)
    await db.execute(delete(ReporteProductoResumen).where(ReporteProductoResumen.producto_id.in_(ids)))

    # El stock que llega de cada duplicado queda en el kárdex del producto conservado
    saldo = stock_destino
    for p in otros:
        cantidad = _f(p.stock_actual)
        if cantidad:
            saldo += cantidad
            db.add(MovimientoKardex(
                negocio_id=negocio_id, producto_id=destino.id, usuario_id=usuario_id,
                tipo=TipoKardex.AJUSTE_POSITIVO if cantidad > 0 else TipoKardex.AJUSTE_NEGATIVO,
                cantidad=abs(cantidad), costo_unitario=_f(p.costo_promedio), saldo_resultante=saldo,
                descripcion=f"Fusión de duplicado: «{p.nombre}»"[:250], referencia_tipo="AJUSTE"))
        p.stock_actual = 0
        p.activo = False
    destino.stock_actual = total
    await db.commit()
    await db.refresh(destino)
    return destino
