"""
[v2.1] Validación del número de identificación fiscal de la empresa, por país.

[APRENDE] Perú (RUC, 11 dígitos):
  - Los dos primeros dígitos dicen el tipo de contribuyente:
      20      → persona jurídica (empresa: SAC, EIRL, SA...)
      10      → persona natural con negocio (RUC a partir del DNI)
      15, 17  → persona natural con otro documento (carné de extranjería, sin DNI...)
      16      → otros (sociedades conyugales, sucesiones indivisas...)
  - El último dígito es de control (módulo 11, pesos 5-4-3-2-7-6-5-4-3-2): así se
    rechazan números mal escritos, no solo los de largo incorrecto.
Para otro país se agrega su validador a VALIDADORES.
"""
from __future__ import annotations

import re

_PESOS_RUC = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
_TIPOS_RUC = {
    "20": "Persona jurídica",
    "10": "Persona natural",
    "15": "Persona natural",
    "17": "Persona natural",
    "16": "Otros (sociedad conyugal, sucesión indivisa)",
}


def _digito_control_ruc(diez: str) -> int:
    r = 11 - sum(int(d) * p for d, p in zip(diez, _PESOS_RUC)) % 11
    return {10: 0, 11: 1}.get(r, r)


def _ruc_pe(valor: str) -> tuple[str, str]:
    ruc = re.sub(r"[\s.-]", "", valor or "")
    if not re.fullmatch(r"\d{11}", ruc):
        raise ValueError("El RUC debe tener 11 dígitos")
    if ruc[:2] not in _TIPOS_RUC:
        raise ValueError("El RUC debe empezar con 20 (empresa) o 10 (persona natural)")
    if _digito_control_ruc(ruc[:10]) != int(ruc[10]):
        raise ValueError("El RUC no es válido: revisa que esté bien escrito")
    return ruc, _TIPOS_RUC[ruc[:2]]


VALIDADORES = {"PE": _ruc_pe}


def validar_id_fiscal(valor: str, pais: str = "PE") -> tuple[str, str]:
    """Devuelve (número normalizado, tipo de contribuyente) o lanza ValueError con un mensaje claro."""
    validador = VALIDADORES.get((pais or "PE").upper())
    if validador is None:
        raise ValueError("Por ahora solo se registran empresas de Perú")
    return validador(valor)


def tipo_contribuyente(ruc: str | None, pais: str = "PE") -> str | None:
    if not ruc:
        return None
    try:
        return validar_id_fiscal(ruc, pais)[1]
    except ValueError:
        return None
