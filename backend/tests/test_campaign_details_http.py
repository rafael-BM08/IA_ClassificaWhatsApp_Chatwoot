from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.api.routes import campaign_details
from app.api.security import SessionContext
from app.models.entities import Campanha, CampanhaDestinatario, CampanhaItem


class _Result:
    def __init__(self, values: list[Any]) -> None:
        self.values = values

    def all(self) -> list[Any]:
        return self.values


class _IsolatedSession:
    def __init__(self, campaign: Campanha, items: list[CampanhaItem], recipients: list[CampanhaDestinatario]) -> None:
        self.campaign = campaign
        self.items = items
        self.recipients = recipients

    def get(self, model: Any, identifier: UUID) -> Any:
        if model is Campanha and identifier == self.campaign.id:
            return self.campaign
        return None

    def scalars(self, query: Any) -> _Result:
        entity = query.column_descriptions[0]["entity"]
        if entity is CampanhaItem:
            return _Result(self.items)
        if entity is CampanhaDestinatario:
            return _Result(self.recipients)
        return _Result([])

    def execute(self, query: Any) -> list[Any]:
        return []


def _campaign_fixture(with_offer: bool, recent: bool) -> tuple[Campanha, list[CampanhaItem], list[CampanhaDestinatario]]:
    now = datetime(2026, 11, 13, 12, 0, tzinfo=UTC) if recent else datetime(2025, 1, 15, 12, 0, tzinfo=UTC)
    campaign_id = uuid4()
    product_id = uuid4()
    campaign = Campanha(
        id=campaign_id,
        nome="Campanha HTTP fictícia",
        descricao=None,
        mensagem="Oferta final persistida\nSimulação de homologação.",
        status="SIMULADA",
        envio_automatico=False,
        ativa=True,
        created_at=now,
        updated_at=now,
    )
    item = CampanhaItem(
        id=uuid4(),
        campanha_id=campaign_id,
        produto_id=product_id,
        oferta_id=uuid4() if with_offer else None,
        codigo_snapshot="P-HTTP",
        descricao_snapshot="Produto fictício",
        unidade_snapshot="CX 10 UN",
        preco_referencia_snapshot=Decimal("120.00"),
        preco_promocional_snapshot=Decimal("89.90") if with_offer else None,
        texto_snapshot="Oferta histórica" if with_offer else "Produto fictício",
        validade_inicio_snapshot=now if with_offer else None,
        validade_fim_snapshot=datetime(2026, 12, 31, tzinfo=UTC) if with_offer else None,
    )
    recipients = [
        CampanhaDestinatario(id=uuid4(), campanha_id=campaign_id, cliente_id=uuid4(), status_simulacao="SIMULADA", simulacao_realizada_em=now),
        CampanhaDestinatario(id=uuid4(), campanha_id=campaign_id, cliente_id=uuid4(), status_simulacao="PENDENTE", simulacao_realizada_em=None),
    ]
    return campaign, [item], recipients


@pytest.mark.parametrize("with_offer", [True, False])
@pytest.mark.parametrize("recent", [True, False])
def test_campaign_details_serializes_old_and_recent_campaigns_without_http_500(with_offer: bool, recent: bool) -> None:
    campaign, items, recipients = _campaign_fixture(with_offer, recent)
    isolated_session = _IsolatedSession(campaign, items, recipients)
    context = SessionContext(user_id=None, username=None, name=None, role="ADMINISTRADOR")
    payload = campaign_details(campaign.id, context, isolated_session).model_dump(mode="json")
    assert payload["campanha"]["mensagem"] == campaign.mensagem
    assert payload["itens"][0]["preco_referencia_snapshot"] == "120.00"
    assert payload["itens"][0]["preco_promocional_snapshot"] == ("89.90" if with_offer else None)
    assert payload["itens"][0]["oferta_id"] is not None if with_offer else payload["itens"][0]["oferta_id"] is None
    assert len(payload["destinatarios"]) == 2
    assert payload["destinatarios"][0]["status_simulacao"] == "SIMULADA"
