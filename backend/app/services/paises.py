"""[v2.2] Datos de cada país para compras: impuesto, moneda, comprobantes y medios de pago.

Perú por defecto. Los códigos de comprobante son los mismos para todos los
países (FACTURA, BOLETA, NOTA_CREDITO…); cambia el nombre que ve el usuario.
"""
from dataclasses import dataclass, field

from app.services.identidad_fiscal import PAIS_POR_DEFECTO, PAISES as _ID


@dataclass(frozen=True)
class ConfigPais:
    codigo: str
    impuesto: str            # IGV / IVA
    tasa: float              # 0.18…
    moneda: str              # ISO 4217
    simbolo: str
    decimales: int
    comprobantes: dict       # código → nombre que ve el usuario
    medios_pago: tuple = field(default_factory=tuple)


_COMUNES = ("EFECTIVO", "TRANSFERENCIA", "TARJETA", "CHEQUE", "OTRO")

PAISES: dict[str, ConfigPais] = {
    "PE": ConfigPais("PE", "IGV", 0.18, "PEN", "S/", 2, {
        "FACTURA": "Factura", "BOLETA": "Boleta de venta", "NOTA_CREDITO": "Nota de crédito",
        "NOTA_DEBITO": "Nota de débito", "TICKET": "Ticket", "OTRO": "Otro / sin comprobante"},
        ("EFECTIVO", "YAPE", "PLIN", "TRANSFERENCIA", "TARJETA", "CHEQUE", "OTRO")),
    "CL": ConfigPais("CL", "IVA", 0.19, "CLP", "$", 0, {
        "FACTURA": "Factura electrónica", "BOLETA": "Boleta electrónica", "NOTA_CREDITO": "Nota de crédito",
        "NOTA_DEBITO": "Nota de débito", "GUIA": "Guía de despacho", "OTRO": "Otro / sin documento"},
        _COMUNES),
    "BO": ConfigPais("BO", "IVA", 0.13, "BOB", "Bs", 2, {
        "FACTURA": "Factura", "NOTA_CREDITO": "Nota de crédito-débito", "RECIBO": "Recibo",
        "OTRO": "Otro / sin factura"},
        ("EFECTIVO", "QR", "TRANSFERENCIA", "TARJETA", "CHEQUE", "OTRO")),
    "CO": ConfigPais("CO", "IVA", 0.19, "COP", "$", 0, {
        "FACTURA": "Factura electrónica", "DOC_EQUIVALENTE": "Documento equivalente (POS)",
        "NOTA_CREDITO": "Nota crédito", "NOTA_DEBITO": "Nota débito", "CUENTA_COBRO": "Cuenta de cobro",
        "OTRO": "Otro / sin documento"},
        ("EFECTIVO", "NEQUI", "DAVIPLATA", "TRANSFERENCIA", "TARJETA", "CHEQUE", "OTRO")),
}

# Comprobantes que dan crédito fiscal (el impuesto se puede descontar)
CON_CREDITO_FISCAL = {"FACTURA", "NOTA_DEBITO"}
MONEDA_EXTRANJERA = "USD"


def config(pais: str | None) -> ConfigPais:
    return PAISES.get((pais or PAIS_POR_DEFECTO).upper(), PAISES[PAIS_POR_DEFECTO])


def catalogo(pais: str | None) -> dict:
    c = config(pais)
    return {
        "pais": c.codigo, "nombre_pais": _ID[c.codigo].nombre, "etiqueta_id": _ID[c.codigo].etiqueta,
        "impuesto": c.impuesto, "tasa_impuesto": c.tasa, "moneda": c.moneda, "simbolo": c.simbolo,
        "decimales": c.decimales, "monedas": [c.moneda, MONEDA_EXTRANJERA],
        "comprobantes": [{"codigo": k, "nombre": v, "credito_fiscal": k in CON_CREDITO_FISCAL}
                         for k, v in c.comprobantes.items()],
        "medios_pago": list(c.medios_pago),
    }
