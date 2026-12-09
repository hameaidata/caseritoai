"""
[v2.1] Identificación fiscal del negocio, por país. Países admitidos: Perú (por
defecto), Chile, Bolivia y Colombia.

[APRENDE] Cada país tiene su número y su forma de comprobarlo:

  PE  RUC (SUNAT)   11 dígitos. Prefijo = tipo: 20 jurídica; 10, 15, 17 natural;
                    16 otros. Dígito de control módulo 11, pesos 5-4-3-2-7-6-5-4-3-2.
                    Se guarda: 20131312955
  CL  RUT (SII)     7-8 dígitos + dígito verificador (0-9 o K), módulo 11 con la
                    serie 2..7 de derecha a izquierda. Empresas: por lo general
                    50.000.000 en adelante. Se guarda: 76123456-K
  CO  NIT (DIAN)    número (cédula o NIT de empresa, 6 a 15 dígitos) + dígito de
                    verificación, módulo 11 con los pesos primos 3, 7, 13, 17, 19,
                    23, 29, 37, 41, 43, 47, 53, 59, 67, 71 de derecha a izquierda.
                    Empresas: 9 dígitos que empiezan en 8 o 9. Se guarda: 900123456-7
  BO  NIT (SIN)     7 a 13 dígitos. No tiene dígito verificador público: termina en
                    un código de 3 dígitos cuyos dos primeros dicen el tipo
                    (01 persona natural, 02 persona jurídica, 03 empresa
                    unipersonal, 04 persona natural extranjera). Se guarda: 1020703023

Un número válido no prueba que exista: eso solo lo dice el ente tributario.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Pais:
    codigo: str
    nombre: str
    etiqueta: str          # nombre del número: RUC, RUT, NIT
    ejemplo: str


PAISES: dict[str, Pais] = {
    "PE": Pais("PE", "Perú", "RUC", "20131312955"),
    "CL": Pais("CL", "Chile", "RUT", "76.123.456-K"),
    "BO": Pais("BO", "Bolivia", "NIT", "1020703023"),
    "CO": Pais("CO", "Colombia", "NIT", "900.123.456-7"),
}
PAIS_POR_DEFECTO = "PE"


# ── Perú ─────────────────────────────────────────────────────────────────────
_PESOS_PE = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
_TIPOS_PE = {"20": "Persona jurídica", "10": "Persona natural", "15": "Persona natural",
             "17": "Persona natural", "16": "Otros (sociedad conyugal, sucesión indivisa)"}


def _pe(valor: str) -> tuple[str, str]:
    ruc = re.sub(r"[\s.-]", "", valor or "")
    if not re.fullmatch(r"\d{11}", ruc):
        raise ValueError("El RUC debe tener 11 dígitos")
    if ruc[:2] not in _TIPOS_PE:
        raise ValueError("El RUC debe empezar con 20 (empresa) o 10 (persona natural)")
    r = 11 - sum(int(d) * p for d, p in zip(ruc[:10], _PESOS_PE)) % 11
    if {10: 0, 11: 1}.get(r, r) != int(ruc[10]):
        raise ValueError("El RUC no es válido: revisa que esté bien escrito")
    return ruc, _TIPOS_PE[ruc[:2]]


# ── Chile ────────────────────────────────────────────────────────────────────
def _cl(valor: str) -> tuple[str, str]:
    v = re.sub(r"[\s.]", "", (valor or "").upper())
    m = re.fullmatch(r"(\d{7,8})-?([\dK])", v)
    if not m:
        raise ValueError("El RUT debe tener 7 u 8 dígitos y su dígito verificador (ej. 76.123.456-K)")
    cuerpo, dv = m.groups()
    suma = sum(int(d) * (2 + i % 6) for i, d in enumerate(reversed(cuerpo)))
    r = 11 - suma % 11
    esperado = {11: "0", 10: "K"}.get(r, str(r))
    if dv != esperado:
        raise ValueError("El RUT no es válido: revisa el dígito verificador")
    tipo = "Persona jurídica" if int(cuerpo) >= 50_000_000 else "Persona natural"
    return f"{int(cuerpo)}-{dv}", tipo


# ── Colombia ─────────────────────────────────────────────────────────────────
_PESOS_CO = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)


def _co(valor: str) -> tuple[str, str]:
    v = re.sub(r"[\s.]", "", valor or "")
    m = re.fullmatch(r"(\d{6,15})-?(\d)", v)
    if not m:
        raise ValueError("El NIT debe incluir su dígito de verificación (ej. 900.123.456-7)")
    cuerpo, dv = m.groups()
    s = sum(int(d) * p for d, p in zip(reversed(cuerpo), _PESOS_CO)) % 11
    esperado = s if s in (0, 1) else 11 - s
    if int(dv) != esperado:
        raise ValueError("El NIT no es válido: revisa el dígito de verificación")
    cuerpo = str(int(cuerpo))
    tipo = "Persona jurídica" if len(cuerpo) == 9 and cuerpo[0] in "89" else "Persona natural"
    return f"{cuerpo}-{dv}", tipo


# ── Bolivia ──────────────────────────────────────────────────────────────────
_TIPOS_BO = {"01": "Persona natural", "02": "Persona jurídica", "03": "Empresa unipersonal",
             "04": "Persona natural extranjera"}


def _bo(valor: str) -> tuple[str, str]:
    nit = re.sub(r"[\s.-]", "", valor or "")
    if not re.fullmatch(r"\d{7,13}", nit):
        raise ValueError("El NIT de Bolivia debe tener entre 7 y 13 dígitos")
    tipo = _TIPOS_BO.get(nit[-3:-1])
    if tipo is None:
        raise ValueError("El NIT no es válido: revisa que esté bien escrito")
    return nit, tipo


VALIDADORES = {"PE": _pe, "CL": _cl, "CO": _co, "BO": _bo}


def normalizar_pais(pais: str | None) -> str:
    p = (pais or PAIS_POR_DEFECTO).strip().upper()
    if p not in PAISES:
        raise ValueError("CaseritoAI está disponible en Perú, Chile, Bolivia y Colombia")
    return p


def validar_id_fiscal(valor: str, pais: str = PAIS_POR_DEFECTO) -> tuple[str, str]:
    """(número normalizado, tipo de contribuyente) o ValueError con un mensaje claro."""
    return VALIDADORES[normalizar_pais(pais)](valor)


def etiqueta(pais: str | None) -> str:
    return PAISES.get((pais or PAIS_POR_DEFECTO).upper(), PAISES[PAIS_POR_DEFECTO]).etiqueta


def tipo_contribuyente(numero: str | None, pais: str | None = PAIS_POR_DEFECTO) -> str | None:
    if not numero:
        return None
    try:
        return validar_id_fiscal(numero, pais or PAIS_POR_DEFECTO)[1]
    except ValueError:
        return None


# ── [v2.1] Negocios registrados antes de que el número fiscal fuera obligatorio ──

def datos_pendientes(numero: str | None, pais: str | None = PAIS_POR_DEFECTO) -> list[str]:
    """Qué datos obligatorios le faltan al negocio. Hoy solo "ruc": vacío o mal
    escrito (los RUC antiguos se guardaban sin validar). La app usa esta lista
    para pedírselos al administrador del negocio al entrar."""
    if not numero:
        return ["ruc"]
    try:
        validar_id_fiscal(numero, pais or PAIS_POR_DEFECTO)
    except ValueError:
        return ["ruc"]
    return []


async def asignar_id_fiscal(db, negocio, pais: str | None, numero: str | None) -> None:
    """Valida y guarda país + número fiscal en `negocio` (sin commit).
    HTTPException 422 si no es válido y 409 si ya lo tiene otro negocio del país."""
    from fastapi import HTTPException
    from sqlalchemy import select
    from app.models.negocio import Negocio
    try:
        p = normalizar_pais(pais or negocio.pais)
        normal, _ = validar_id_fiscal(numero or "", p)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    if (await db.execute(select(Negocio.id).where(Negocio.pais == p, Negocio.ruc == normal,
                                                   Negocio.id != negocio.id))).first():
        raise HTTPException(status_code=409, detail=(
            f"Ese {etiqueta(p)} ya está registrado en otro negocio de CaseritoAI. "
            "Si es tuyo, escríbenos desde Soporte."))
    negocio.pais, negocio.ruc = p, normal
