import uuid
from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest

from app.models import (
    Campanha,
    CampanhaAgendamento,
    CampanhaAgendamentoDestinatario,
    CampanhaEvento,
)
from app.schemas.catalog import CampanhaUpdate
from app.services.campaign_lifecycle import campaign_block_reason, validate_window
from app.services.campaign_management import (
    CampaignManagementError,
    archive_campaign,
    update_campaign,
)


def _campaign() -> Campanha:
    return Campanha(id=uuid.uuid4(), nome="Oferta", mensagem="Oferta em imagem", envio_automatico=True)


def test_window_includes_both_boundary_dates() -> None:
    today = date(2026, 12, 24)
    campaign = _campaign()
    campaign.inicio_em = today
    campaign.fim_em = today
    assert campaign_block_reason(campaign, today) is None
    assert campaign_block_reason(campaign, today + timedelta(days=1)) == "Campanha expirada"
    assert campaign_block_reason(campaign, today - timedelta(days=1)) == "Campanha ainda não iniciou"
    with pytest.raises(ValueError, match="anterior"):
        validate_window(today, today - timedelta(days=1))


def test_archiving_cancels_only_pending_rows_and_keeps_campaign() -> None:
    campaign = _campaign()
    schedule = CampanhaAgendamento(id=uuid.uuid4(), status="ATIVO")
    pending = CampanhaAgendamentoDestinatario(status="PENDENTE")
    sent = CampanhaAgendamentoDestinatario(status="SOLICITADO")
    session = MagicMock()
    session.scalars.side_effect = [[schedule], [pending]]
    archive_campaign(session, campaign, uuid.uuid4())
    assert campaign.excluida_em is not None
    assert schedule.status == "PARADO"
    assert pending.status == "CANCELADO"
    assert sent.status == "SOLICITADO"
    assert isinstance(session.add.call_args.args[0], CampanhaEvento)
    session.commit.assert_called_once()


def test_existing_history_prevents_content_edit_but_allows_dates() -> None:
    campaign = _campaign()
    session = MagicMock()
    session.scalar.return_value = uuid.uuid4()
    changed = CampanhaUpdate(nome="Nova oferta", mensagem="Texto novo", inicio_em=date(2026, 12, 24))
    with pytest.raises(CampaignManagementError, match="histórico"):
        update_campaign(session, campaign, changed, uuid.uuid4())
    assert campaign.mensagem == "Oferta em imagem"
    unchanged = CampanhaUpdate(nome="Nova oferta", mensagem="Oferta em imagem", inicio_em=date(2026, 12, 24))
    update_campaign(session, campaign, unchanged, uuid.uuid4())
    assert campaign.nome == "Nova oferta"
    assert campaign.inicio_em == date(2026, 12, 24)
