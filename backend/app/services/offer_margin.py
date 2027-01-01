"""Margem apresentada e política de preço para ofertas."""

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

DEDUCAO_PERCENTUAL = Decimal("2.777959")


def margem_apresentada(preco: Decimal, custo: Decimal) -> Decimal:
    if preco <= 0 or custo <= 0:
        raise ValueError("preço e custo devem ser positivos")
    return ((preco - custo) / preco * 100) - DEDUCAO_PERCENTUAL


def politica_oferta(preco: Decimal, custo: Decimal, vencimento: date | None) -> tuple[Decimal, bool, str]:
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    dias = (vencimento - hoje).days if vencimento else None
    if dias is not None and dias <= 2:
        return Decimal(0), preco >= custo, "Preço mínimo igual ao custo"
    minimo = Decimal(3) if dias is not None and dias <= 30 else Decimal(8)
    return minimo, margem_apresentada(preco, custo) >= minimo, f"Margem mínima de {minimo}%"


def arredondar_margem(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
