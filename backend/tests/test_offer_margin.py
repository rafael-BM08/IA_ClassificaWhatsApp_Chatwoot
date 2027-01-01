from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.services.offer_margin import (
    arredondar_margem,
    margem_apresentada,
    politica_oferta,
)


def test_margem_apresentada_reproduz_exemplo_comercial() -> None:
    margem = margem_apresentada(Decimal("49.00"), Decimal("36.80"))
    assert arredondar_margem(margem) == Decimal("22.12")


def test_limites_por_vencimento() -> None:
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    preco = Decimal("110.00")
    custo = Decimal("100.00")
    assert politica_oferta(preco, custo, hoje + timedelta(days=31))[1] is False
    assert politica_oferta(preco, custo, hoje + timedelta(days=30))[1] is True
    assert politica_oferta(preco, custo, hoje + timedelta(days=3))[0] == Decimal(3)
    assert politica_oferta(custo, custo, hoje + timedelta(days=2))[1] is True
    assert politica_oferta(Decimal("99.99"), custo, hoje - timedelta(days=1))[1] is False
    assert politica_oferta(preco, custo, None)[0] == Decimal(8)
