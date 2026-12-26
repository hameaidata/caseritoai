"""[v2.2] Compras por voz y lectura de comprobantes (XML, foto o PDF).

- Voz: usa los minutos de voz del plan (como clientes y ventas).
- XML de comprobante electrónico: se lee sin IA, gratis para todos los planes
  (Perú y Colombia UBL 2.1, Chile DTE del SII, Bolivia SIAT).
- Foto o PDF: servicio adicional fuera del plan. El negocio lo pide por correo
  (solicitar_servicio), el superadmin lo activa con un cupo de documentos al mes
  y cada lectura queda en consumo_ia (funcion = "documento_compra").

Todo devuelve un BorradorCompra para "Revisar y confirmar": nada se guarda aquí.
"""
from __future__ import annotations

import base64
import json
import logging
from datetime import date, datetime, timedelta, timezone

from defusedxml import ElementTree as DET
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.configuracion import ConfiguracionNegocio
from app.models.inventario import Producto
from app.models.plan import ConsumoIA
from app.schemas.compras import BorradorCompra, LineaCompra, ProveedorRef, ServicioDocumentos
from app.services import paises
from app.services.compras_service import completar_borrador, hoy, pais_negocio
from app.services.identidad_fiscal import etiqueta

log = logging.getLogger("compras")
FUNCION_DOCUMENTO = "documento_compra"
MAX_BYTES = 8 * 1024 * 1024


# ── Formato común que devuelve la IA (voz o documento) ──────────────────────

def _instrucciones(pais: str) -> str:
    cfg = paises.config(pais)
    tipos = ", ".join(f"{k} ({v})" for k, v in cfg.comprobantes.items() if k != "NOTA_CREDITO")
    return f"""Extraes los datos de una compra de una bodega/tienda a su proveedor en {paises._ID[pais].nombre}.
Moneda local {cfg.moneda}. El identificador tributario del proveedor es el {etiqueta(pais)}.
Responde SOLO un JSON con esta forma (usa null si un dato no aparece; no inventes):
{{"proveedor": {{"nombre": str|null, "ruc": str|null, "direccion": str|null}},
  "tipo_comprobante": uno de [{tipos}] o null,
  "serie": str|null, "numero": str|null, "fecha_emision": "AAAA-MM-DD"|null,
  "moneda": "{cfg.moneda}"|"USD"|null, "condicion": "CONTADO"|"CREDITO"|null, "dias_credito": int|null,
  "fecha_vencimiento": "AAAA-MM-DD"|null, "total": number|null, "impuesto": number|null,
  "lineas": [{{"codigo": str|null, "descripcion": str, "presentacion": str|null,
              "cantidad": number, "unidades_por_presentacion": number|null,
              "precio_unitario": number, "subtotal": number|null}}]}}
Reglas: "precio_unitario" es el precio de UNA de las cantidades indicadas (si la boleta muestra
24 unidades a 2.875 en una caja, cantidad=24, unidades_por_presentacion=1, precio_unitario=2.875).
Si se dice "al crédito 15 días", condicion=CREDITO y dias_credito=15. Números con punto decimal."""


def _f(v) -> float | None:
    try:
        return float(str(v).replace(",", "")) if v not in (None, "") else None
    except ValueError:
        return None


def _fecha(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def borrador_desde_json(d: dict, origen: str) -> BorradorCompra:
    prov = d.get("proveedor") or {}
    lineas = []
    for l in d.get("lineas") or []:
        cant, pu, sub = _f(l.get("cantidad")), _f(l.get("precio_unitario")), _f(l.get("subtotal"))
        if not cant or cant <= 0:
            continue
        if pu is None and sub is not None:
            pu = sub / cant
        if pu is not None and pu < 0:
            continue
        if pu is None:
            if origen != "VOZ":
                continue
            pu = 0.0          # [v2.2] dictado sin precio: se completa con la última compra o se pide
        lineas.append(LineaCompra(codigo_proveedor=(str(l["codigo"])[:50] if l.get("codigo") else None),
                                  descripcion=(str(l.get("descripcion") or "-")[:300] or "-"),
                                  presentacion=(str(l["presentacion"])[:50] if l.get("presentacion") else None),
                                  # [v2.2] por voz, sin "unidades por caja" se completa con la última compra
                                  cantidad=cant, factor=_f(l.get("unidades_por_presentacion")) or (None if origen == "VOZ" else 1),
                                  costo_unitario=round(pu, 4), subtotal=sub))
    emision = _fecha(d.get("fecha_emision")) or hoy()
    if emision > hoy() + timedelta(days=1):
        emision = hoy()
    condicion = "CREDITO" if str(d.get("condicion") or "").upper().startswith("CRED") else "CONTADO"
    vence = _fecha(d.get("fecha_vencimiento"))
    if condicion == "CREDITO" and not vence and d.get("dias_credito"):
        try:
            vence = emision + timedelta(days=int(d["dias_credito"]))
        except (TypeError, ValueError):
            pass
    total = _f(d.get("total"))
    return BorradorCompra(
        proveedor=(ProveedorRef(nombre=str(prov.get("nombre") or prov.get("ruc"))[:200], ruc=prov.get("ruc"),
                                direccion=prov.get("direccion")) if (prov.get("nombre") or prov.get("ruc")) else None),
        tipo_comprobante=str(d.get("tipo_comprobante") or "BOLETA").upper(), serie=d.get("serie"),
        numero=(str(d["numero"]) if d.get("numero") is not None else None), fecha_emision=emision,
        moneda=(str(d["moneda"]).upper() if d.get("moneda") else None), condicion=condicion, fecha_vencimiento=vence,
        total=total if total and total > 0 else None, impuesto=_f(d.get("impuesto")), lineas=lineas, origen=origen)


# ── Voz ──────────────────────────────────────────────────────────────────────

_REGLAS_DICTADO = """
El usuario DICTA la compra en voz alta, como habla en la bodega. Reglas del dictado:
- "dos cajas de Inca Kola de 24 a 30 soles la caja" → cantidad=2, presentacion="CAJA", unidades_por_presentacion=24,
  precio_unitario=30. La cantidad es el número de cajas/paquetes/sacos que llegaron; el precio es por cada una.
- "tres paquetes de fideos por 15 soles" (precio total de la línea) → cantidad=3, subtotal=15, precio_unitario=5.
- "cinco kilos de azúcar a 4.20" → cantidad=5, presentacion="KG", unidades_por_presentacion=1, precio_unitario=4.20.
- Si no dice cuántas unidades trae cada caja/paquete, unidades_por_presentacion=null (el sistema usa la última compra).
- Si no dice el precio de un producto, precio_unitario=null: NUNCA inventes un precio.
- "de Distribuidora Lima", "a Gloria", "del proveedor X" es el proveedor. "al crédito"/"lo debo" = CREDITO.
- La presentación del producto ("de 1 litro", "de 500 ml", "de 5 kilos") va en descripcion, no en cantidad.
Si el producto se parece a uno de esta lista, usa ese nombre EXACTO en descripcion (los primeros son los que más
se le compran a este proveedor): """


async def interpretar_voz(db, usuario, audio_base64: str | None, texto: str | None,
                          proveedor_id=None) -> BorradorCompra:
    from app.services.voz_service import completar_json, sesion_ia, transcribir_audio
    from app.services.voz_ventas import contexto
    from app.models.proveedor import DetalleCompra, MovimientoProveedor
    from sqlalchemy import func as _func
    pais = await pais_negocio(db, usuario.negocio_id)
    # Productos que más se le compran a este proveedor primero; luego el resto del inventario
    frecuentes: list[str] = []
    if proveedor_id:
        frecuentes = list((await db.execute(
            select(Producto.nombre).join(DetalleCompra, DetalleCompra.producto_id == Producto.id)
            .join(MovimientoProveedor, MovimientoProveedor.id == DetalleCompra.movimiento_id)
            .where(MovimientoProveedor.proveedor_id == proveedor_id, Producto.activo == True)  # noqa: E712
            .group_by(Producto.nombre).order_by(_func.max(MovimientoProveedor.created_at).desc()).limit(80)
        )).scalars().all())
    resto = (await db.execute(select(Producto.nombre).where(Producto.negocio_id == usuario.negocio_id,
                                                            Producto.activo == True)  # noqa: E712
                              .order_by(Producto.nombre).limit(300))).scalars().all()
    nombres = list(dict.fromkeys([*frecuentes, *resto]))[:300]
    prompt_audio, _ = await contexto(db, usuario.negocio_id)
    async with sesion_ia(db, usuario, "voz_compra") as ctx:
        transcripcion = texto or ""
        if audio_base64 and not texto:
            transcripcion = await transcribir_audio(ctx.client, audio_base64, ctx.modelo_transcripcion, ctx,
                                                    prompt=prompt_audio.replace("Venta en una bodega", "Compra de una bodega a su proveedor"))
        if not transcripcion.strip():
            raise HTTPException(422, "No se entendió el audio. Intenta de nuevo, más cerca del micrófono.")
        contenido = await completar_json(ctx, [
            {"role": "system", "content": _instrucciones(pais) + _REGLAS_DICTADO + "; ".join(nombres)},
            {"role": "user", "content": f"Fecha de hoy: {hoy().isoformat()}.\nDictado: {transcripcion}"},
        ], max_tokens=1200)
    try:
        b = borrador_desde_json(json.loads(contenido), "VOZ")
    except (json.JSONDecodeError, TypeError, ValueError):
        raise HTTPException(422, "No se pudo interpretar el dictado. Intenta de nuevo o llena el formulario.") from None
    b.transcripcion_voz = transcripcion
    if proveedor_id and not b.proveedor_id and not b.proveedor:
        b.proveedor_id = proveedor_id          # el proveedor ya elegido en la pantalla
    return await completar_borrador(db, usuario, b)


# ── XML de comprobante electrónico (sin IA) ─────────────────────────────────

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _hijos(e, *ruta):
    actuales = [e]
    for nombre in ruta:
        actuales = [h for a in actuales for h in a if _local(h.tag) == nombre]
    return actuales


def _uno(e, *ruta):
    r = _hijos(e, *ruta)
    return (r[0].text or "").strip() if r and r[0].text else None


def _ubl(raiz) -> dict:
    """Perú (SUNAT) y Colombia (DIAN): Invoice / CreditNote UBL 2.1."""
    if _local(raiz.tag) == "AttachedDocument":       # Colombia envuelve la factura en CDATA
        for d in raiz.iter():
            if _local(d.tag) == "Description" and d.text and "<" in d.text and "Invoice" in d.text:
                return _ubl(DET.fromstring(d.text.strip().encode()))
    sup = (_hijos(raiz, "AccountingSupplierParty", "Party") or [raiz])[0]
    ruc = _uno(sup, "PartyIdentification", "ID") or _uno(sup, "PartyTaxScheme", "CompanyID")
    nombre = (_uno(sup, "PartyLegalEntity", "RegistrationName") or _uno(sup, "PartyName", "Name")
              or _uno(sup, "PartyTaxScheme", "RegistrationName"))
    ident = _uno(raiz, "ID") or ""
    serie, _, numero = ident.rpartition("-")
    codigo_tipo = _uno(raiz, "InvoiceTypeCode") or ""
    tipo = {"01": "FACTURA", "03": "BOLETA", "07": "NOTA_CREDITO", "08": "NOTA_DEBITO", "12": "TICKET"}.get(
        codigo_tipo, "FACTURA")
    lineas = []
    for li in _hijos(raiz, "InvoiceLine") or _hijos(raiz, "CreditNoteLine"):
        cant_e = [h for h in li if _local(h.tag) in ("InvoicedQuantity", "CreditedQuantity")]
        lineas.append({"codigo": _uno(li, "Item", "SellersItemIdentification", "ID"),
                       "descripcion": _uno(li, "Item", "Description") or "-",
                       "presentacion": cant_e[0].get("unitCode") if cant_e else None,
                       "cantidad": _f(cant_e[0].text) if cant_e else None,
                       "precio_unitario": _f(_uno(li, "Price", "PriceAmount")),
                       "subtotal": _f(_uno(li, "LineExtensionAmount"))})
    vence = _uno(raiz, "PaymentMeans", "PaymentDueDate") or _uno(raiz, "DueDate")
    credito = any((t.text or "").strip().lower().startswith(("credito", "crédito"))
                  for t in raiz.iter() if _local(t.tag) == "PaymentMeansCode") or \
        any((t.text or "").strip().lower() == "credito" for t in raiz.iter() if _local(t.tag) == "PaymentTermsID")
    return {"proveedor": {"ruc": ruc, "nombre": nombre}, "tipo_comprobante": tipo,
            "serie": serie or None, "numero": numero or ident, "fecha_emision": _uno(raiz, "IssueDate"),
            "moneda": _uno(raiz, "DocumentCurrencyCode"), "condicion": "CREDITO" if (vence or credito) else "CONTADO",
            "fecha_vencimiento": vence, "total": _f(_uno(raiz, "LegalMonetaryTotal", "PayableAmount")),
            "impuesto": _f(_uno(raiz, "TaxTotal", "TaxAmount")), "lineas": lineas}


def _dte(raiz) -> dict:
    """Chile: DTE del SII (Documento / Encabezado / Detalle)."""
    doc = next((e for e in raiz.iter() if _local(e.tag) == "Documento"), raiz)
    tipo = {"33": "FACTURA", "34": "FACTURA", "39": "BOLETA", "41": "BOLETA", "52": "GUIA",
            "56": "NOTA_DEBITO", "61": "NOTA_CREDITO"}.get(_uno(doc, "Encabezado", "IdDoc", "TipoDTE") or "", "FACTURA")
    lineas = [{"codigo": _uno(d, "CdgItem", "VlrCodigo"), "descripcion": _uno(d, "NmbItem") or "-",
               "presentacion": _uno(d, "UnmdItem"), "cantidad": _f(_uno(d, "QtyItem")) or 1,
               "precio_unitario": _f(_uno(d, "PrcItem")), "subtotal": _f(_uno(d, "MontoItem"))}
              for d in _hijos(doc, "Detalle")]
    return {"proveedor": {"ruc": _uno(doc, "Encabezado", "Emisor", "RUTEmisor"),
                          "nombre": _uno(doc, "Encabezado", "Emisor", "RznSoc")},
            "tipo_comprobante": tipo, "serie": None, "numero": _uno(doc, "Encabezado", "IdDoc", "Folio"),
            "fecha_emision": _uno(doc, "Encabezado", "IdDoc", "FchEmis"), "moneda": "CLP",
            "condicion": "CREDITO" if _uno(doc, "Encabezado", "IdDoc", "FmaPago") == "2" else "CONTADO",
            "fecha_vencimiento": _uno(doc, "Encabezado", "IdDoc", "FchVenc"),
            "total": _f(_uno(doc, "Encabezado", "Totales", "MntTotal")),
            "impuesto": _f(_uno(doc, "Encabezado", "Totales", "IVA")), "lineas": lineas}


def _siat(raiz) -> dict:
    """Bolivia: factura electrónica del SIAT (cabecera / detalle)."""
    cab = (_hijos(raiz, "cabecera") or [raiz])[0]
    lineas = [{"codigo": _uno(d, "codigoProducto"), "descripcion": _uno(d, "descripcion") or "-",
               "cantidad": _f(_uno(d, "cantidad")) or 1, "precio_unitario": _f(_uno(d, "precioUnitario")),
               "subtotal": _f(_uno(d, "subTotal"))} for d in _hijos(raiz, "detalle")]
    return {"proveedor": {"ruc": _uno(cab, "nitEmisor"), "nombre": _uno(cab, "razonSocialEmisor")},
            "tipo_comprobante": "FACTURA", "serie": None, "numero": _uno(cab, "numeroFactura"),
            "fecha_emision": (_uno(cab, "fechaEmision") or "")[:10] or None, "moneda": "BOB", "condicion": "CONTADO",
            "total": _f(_uno(cab, "montoTotal")), "impuesto": None, "lineas": lineas}


def leer_xml(contenido: bytes) -> dict:
    try:
        raiz = DET.fromstring(contenido)
    except Exception:
        raise HTTPException(422, "El archivo XML no se pudo leer") from None
    nombre = _local(raiz.tag)
    if nombre in ("Invoice", "CreditNote", "DebitNote", "AttachedDocument"):
        return _ubl(raiz)
    if nombre in ("DTE", "EnvioDTE", "Documento") or any(_local(e.tag) == "RUTEmisor" for e in raiz.iter()):
        return _dte(raiz)
    if any(_local(e.tag) == "nitEmisor" for e in raiz.iter()):
        return _siat(raiz)
    raise HTTPException(422, "El XML no es un comprobante electrónico reconocido (SUNAT, SII, SIAT o DIAN)")


# ── Servicio adicional: foto o PDF con IA ────────────────────────────────────

async def _config_negocio(db, negocio_id) -> ConfiguracionNegocio | None:
    return (await db.execute(select(ConfiguracionNegocio).where(
        ConfiguracionNegocio.negocio_id == negocio_id))).scalar_one_or_none()


async def usados_mes(db, negocio_id) -> int:
    inicio = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (await db.execute(select(func.count()).select_from(ConsumoIA).where(
        ConsumoIA.negocio_id == negocio_id, ConsumoIA.funcion == FUNCION_DOCUMENTO, ConsumoIA.exito == True,  # noqa: E712
        ConsumoIA.created_at >= inicio))).scalar_one()


async def estado_servicio(db, negocio_id) -> ServicioDocumentos:
    cfg = await _config_negocio(db, negocio_id)
    activo = bool(cfg and cfg.lectura_documentos_activa)
    cupo = int(cfg.lectura_documentos_cupo or 0) if cfg else 0
    usados = await usados_mes(db, negocio_id)
    return ServicioDocumentos(activo=activo, cupo_mensual=cupo, usados_mes=usados,
                              disponibles=max(cupo - usados, 0) if activo else 0,
                              solicitado_at=cfg.lectura_documentos_solicitada_at if cfg else None)


async def leer_documento(db, usuario, contenido: bytes, nombre: str, mime: str | None) -> BorradorCompra:
    if not contenido:
        raise HTTPException(422, "El archivo está vacío")
    if len(contenido) > MAX_BYTES:
        raise HTTPException(413, "El archivo supera 8 MB. Toma la foto con menos resolución.")
    nombre_l = (nombre or "").lower()
    es_xml = nombre_l.endswith(".xml") or (mime or "").endswith("xml") or contenido.lstrip()[:5] == b"<?xml"
    if es_xml:
        b = borrador_desde_json(leer_xml(contenido), "XML")
        return await completar_borrador(db, usuario, b)

    es_pdf = nombre_l.endswith(".pdf") or mime == "application/pdf" or contenido[:4] == b"%PDF"
    es_img = (mime or "").startswith("image/") or nombre_l.endswith((".jpg", ".jpeg", ".png", ".webp", ".heic"))
    if not (es_pdf or es_img):
        raise HTTPException(415, "Sube una foto (JPG/PNG), un PDF o el XML del comprobante")
    servicio = await estado_servicio(db, usuario.negocio_id)
    if not servicio.activo:
        raise HTTPException(402, "Leer boletas y facturas desde una foto o PDF es un servicio adicional que no "
                                 "está incluido en tu plan. Puedes solicitarlo por correo desde esta pantalla. "
                                 "El XML del comprobante electrónico sí lo puedes subir gratis.")
    if servicio.disponibles <= 0:
        raise HTTPException(402, f"Ya usaste los {servicio.cupo_mensual} documentos de este mes. "
                                 "Puedes solicitar más por correo o subir el XML del comprobante.")

    from app.services.voz_service import ContextoIA, get_openai_client, registrar_consumo, resolver_clave
    from app.services import planes_service
    clave, propia = await resolver_clave(usuario.negocio_id, db)
    if not clave:
        raise HTTPException(400, "No hay clave OpenAI configurada")
    cfg = await planes_service.config(db)
    ctx = ContextoIA(client=get_openai_client(clave), modelo_transcripcion="",
                     modelo_texto=(cfg.modelo_interpretacion if cfg and cfg.modelo_interpretacion else "gpt-4o-mini"),
                     clave_propia=propia)
    pais = await pais_negocio(db, usuario.negocio_id)
    b64 = base64.b64encode(contenido).decode()
    if es_pdf:
        adjunto = {"type": "file", "file": {"filename": nombre or "comprobante.pdf",
                                            "file_data": f"data:application/pdf;base64,{b64}"}}
    else:
        adjunto = {"type": "image_url", "image_url": {"url": f"data:{mime or 'image/jpeg'};base64,{b64}", "detail": "high"}}
    exito = False
    try:
        from app.services.voz_service import completar_json
        contenido_json = await completar_json(ctx, [
            {"role": "system", "content": _instrucciones(pais) + "\nLees la FOTO o el PDF de un comprobante."},
            {"role": "user", "content": [{"type": "text", "text": f"Fecha de hoy: {hoy().isoformat()}. "
                                          "Extrae el comprobante."}, adjunto]},
        ], max_tokens=2500)
        datos = json.loads(contenido_json)
        exito = True
    except json.JSONDecodeError:
        raise HTTPException(422, "No se pudo leer el comprobante. Prueba con una foto más nítida.") from None
    except HTTPException:
        raise
    except Exception as e:
        from app.services.voz_service import error_voz_http
        raise error_voz_http(e, "leer el comprobante") from None
    finally:
        await registrar_consumo(db, usuario, FUNCION_DOCUMENTO, ctx, exito)
    b = borrador_desde_json(datos, "DOCUMENTO")
    if not b.lineas and not b.total:
        b.avisos.append("No se encontraron datos en la imagen: revisa que se vea completo el comprobante")
    return await completar_borrador(db, usuario, b)


async def solicitar_servicio(db, usuario, mensaje: str | None) -> ServicioDocumentos:
    from app.models.negocio import Negocio
    from app.services.email_service import _envoltorio_html, enviar_email
    from app.services.realtime_service import notificar_negocio
    cfg = await _config_negocio(db, usuario.negocio_id)
    if cfg is None:
        cfg = ConfiguracionNegocio(negocio_id=usuario.negocio_id)
        db.add(cfg)
    ahora = datetime.now(timezone.utc)
    if cfg.lectura_documentos_solicitada_at and ahora - cfg.lectura_documentos_solicitada_at < timedelta(hours=12):
        raise HTTPException(429, "Ya enviamos tu solicitud. Te escribiremos pronto al correo del negocio.")
    cfg.lectura_documentos_solicitada_at = ahora
    await db.commit()
    neg = (await db.execute(select(Negocio).where(Negocio.id == usuario.negocio_id))).scalar_one()
    pais = paises._ID.get(neg.pais or "PE")
    detalle = (mensaje or "").strip()[:500]
    texto = (f"Solicitud: lectura de boletas/facturas (foto o PDF)\n\nNegocio: {neg.nombre}\n"
             f"{etiqueta(neg.pais)}: {neg.ruc or '-'} · País: {pais.nombre if pais else neg.pais}\n"
             f"Celular: {neg.celular or '-'}\nUsuario: {usuario.nombre} <{usuario.email}>\nMensaje: {detalle or '-'}\n\n"
             "Actívalo en Negocios y pagos → Lectura de documentos.")
    html = "".join(f"<p style='margin:0 0 6px;color:#0F172A'>{l}</p>" for l in texto.split("\n") if l)
    try:
        from app.api.v1.endpoints.suscripcion import _EMAIL_DESARROLLADOR, _negocios_superadmin_ids
        await enviar_email(_EMAIL_DESARROLLADOR, f"Lectura de documentos — {neg.nombre}",
                           _envoltorio_html("Solicitud de servicio adicional", html), texto)
        for nid in await _negocios_superadmin_ids(db):
            await notificar_negocio(nid, "solicitud_lectura_documentos", {"negocio_id": str(neg.id), "negocio_nombre": neg.nombre})
    except Exception:
        log.exception("No se pudo enviar la solicitud de lectura de documentos")
    return await estado_servicio(db, usuario.negocio_id)
