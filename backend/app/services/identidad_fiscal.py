"""
[v2.1] Identificación fiscal del negocio. [v2.2] Por ahora solo Perú.

  PE  RUC (SUNAT)   11 dígitos. Prefijo = tipo: 20 jurídica; 10, 15, 17 natural;
                    16 otros. Dígito de control módulo 11, pesos 5-4-3-2-7-6-5-4-3-2.
                    Se guarda: 20131312955

Un negocio de otro país registrado antes (si lo hubiera) queda con "datos pendientes"
y la app le pide su RUC; al guardarlo pasa a Perú.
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


# [v2.2] Por ahora CaseritoAI es solo para Perú (RUC de SUNAT).
PAISES: dict[str, Pais] = {
    "PE": Pais("PE", "Perú", "RUC", "20131312955"),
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


VALIDADORES = {"PE": _pe}


def normalizar_pais(pais: str | None) -> str:
    p = (pais or PAIS_POR_DEFECTO).strip().upper()
    if p not in PAISES:
        raise ValueError("Por ahora CaseritoAI solo está disponible en Perú (RUC de SUNAT)")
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
