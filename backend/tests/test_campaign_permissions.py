from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.api.routes import _campaign_for_context
from app.api.security import SessionContext
from app.models.entities import Campanha


class _CampaignSession:
    def __init__(self, campaign: Campanha) -> None:
        self.campaign = campaign

    def get(self, model: type, identifier: object) -> Campanha | None:
        if model is Campanha and identifier == self.campaign.id:
            return self.campaign
        return None


def _campaign(owner_id: UUID) -> Campanha:
    return Campanha(
        id=uuid4(),
        responsavel_id=owner_id,
        nome="Campanha fictícia",
        mensagem="Mensagem fictícia",
        status="RASCUNHO",
        ativa=False,
    )


def _context(user_id: UUID, role: str) -> SessionContext:
    return SessionContext(
        user_id=str(user_id),
        username="operador-teste",
        name="Operador de teste",
        role=role,
    )


def test_vendor_can_access_campaign_they_created() -> None:
    owner_id = uuid4()
    campaign = _campaign(owner_id)

    result = _campaign_for_context(
        _CampaignSession(campaign), campaign.id, _context(owner_id, "VENDEDOR")
    )

    assert result is campaign


def test_vendor_cannot_access_another_operators_campaign() -> None:
    campaign = _campaign(uuid4())

    with pytest.raises(HTTPException) as error:
        _campaign_for_context(
            _CampaignSession(campaign), campaign.id, _context(uuid4(), "VENDEDOR")
        )

    assert error.value.status_code == 404


def test_administrator_can_access_campaign_owned_by_another_operator() -> None:
    campaign = _campaign(uuid4())

    result = _campaign_for_context(
        _CampaignSession(campaign), campaign.id, _context(uuid4(), "ADMINISTRADOR")
    )

    assert result is campaign
