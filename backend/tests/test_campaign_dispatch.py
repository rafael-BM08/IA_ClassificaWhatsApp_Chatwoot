import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.config import Settings
from app.services import campaign_dispatch
from app.services.whatsapp import ChannelError


def _settings(enabled: bool = True) -> Settings:
    return Settings(
        whatsapp_campaign_send_enabled=enabled,
        whatsapp_provider="WHATSAPP_WEB",
        whatsapp_external_send_enabled=True,
        whatsapp_current_db_test_send_enabled=True,
    )


def _context(owner_id: uuid.UUID) -> SimpleNamespace:
    return SimpleNamespace(role="VENDEDOR", user_id=str(owner_id))


def test_campaign_send_disabled_never_contacts_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = AsyncMock()
    monkeypatch.setattr(campaign_dispatch, "first_contact", provider)

    with pytest.raises(ChannelError, match="desabilitado"):
        asyncio.run(campaign_dispatch.dispatch_campaign(MagicMock(), _settings(False), _context(uuid.uuid4()), uuid.uuid4()))

    provider.assert_not_awaited()


def test_vendor_cannot_send_another_vendors_campaign(monkeypatch: pytest.MonkeyPatch) -> None:
    owner_id = uuid.uuid4()
    session = MagicMock()
    session.scalar.return_value = SimpleNamespace(responsavel_id=owner_id, status="SIMULADA")
    monkeypatch.setattr(campaign_dispatch, "enabled", lambda *_args, **_kwargs: None)
    provider = AsyncMock()
    monkeypatch.setattr(campaign_dispatch, "first_contact", provider)

    with pytest.raises(ChannelError, match="não encontrada"):
        asyncio.run(campaign_dispatch.dispatch_campaign(session, _settings(), _context(uuid.uuid4()), uuid.uuid4()))

    provider.assert_not_awaited()


@pytest.mark.parametrize("first_blocked", [False, True])
def test_send_four_authorized_recipients_once(monkeypatch: pytest.MonkeyPatch, first_blocked: bool) -> None:
    campaign_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    recipients = [SimpleNamespace(cliente_id=uuid.uuid4(), permitido_envio_teste=True, enviado_em=None) for _ in range(4)]
    clients = {recipient.cliente_id: SimpleNamespace(id=recipient.cliente_id, autorizado_mensagens_teste=True) for recipient in recipients}
    sources = [SimpleNamespace(id=uuid.uuid4()) for _ in recipients]
    campaign = SimpleNamespace(responsavel_id=owner_id, status="SIMULADA")
    session = MagicMock()
    session.scalar.side_effect = [campaign, uuid.uuid4(), *sources]
    session.scalars.side_effect = [recipients, []]
    session.get.side_effect = lambda _model, identifier: clients[identifier]
    repo = MagicMock()
    repo.delivery.return_value = None
    monkeypatch.setattr(campaign_dispatch, "WhatsAppRepository", lambda _session: repo)
    monkeypatch.setattr(campaign_dispatch, "enabled", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(campaign_dispatch, "campaign_simulation_block_reason", lambda *_args: None)
    message = SimpleNamespace(id=uuid.uuid4())
    provider = AsyncMock(return_value=message)
    if first_blocked:
        provider.side_effect = [ChannelError("resultado incerto"), message, message, message]
    monkeypatch.setattr(campaign_dispatch, "first_contact", provider)

    result = asyncio.run(campaign_dispatch.dispatch_campaign(session, _settings(), _context(owner_id), campaign_id))

    assert len(result["enviados"]) == (3 if first_blocked else 4)
    assert len(result["falhas"]) == int(first_blocked)
    assert provider.await_count == 4
    assert campaign.status == ("SIMULADA" if first_blocked else "ENVIO_SOLICITADO")
    assert (recipients[0].enviado_em is None) == first_blocked
    assert all(recipient.enviado_em is not None for recipient in recipients[1:])


def test_existing_attempt_is_not_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    owner_id = uuid.uuid4()
    recipient = SimpleNamespace(cliente_id=uuid.uuid4(), permitido_envio_teste=True, enviado_em=None)
    client = SimpleNamespace(id=recipient.cliente_id, autorizado_mensagens_teste=True)
    session = MagicMock()
    session.scalar.side_effect = [SimpleNamespace(responsavel_id=owner_id, status="SIMULADA"), uuid.uuid4(), SimpleNamespace(id=uuid.uuid4())]
    session.scalars.side_effect = [[recipient], []]
    session.get.return_value = client
    repo = MagicMock()
    repo.delivery.return_value = SimpleNamespace(estado="ENVIADO", created_at=None)
    monkeypatch.setattr(campaign_dispatch, "WhatsAppRepository", lambda _session: repo)
    monkeypatch.setattr(campaign_dispatch, "enabled", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(campaign_dispatch, "campaign_simulation_block_reason", lambda *_args: None)
    provider = AsyncMock()
    monkeypatch.setattr(campaign_dispatch, "first_contact", provider)

    result = asyncio.run(campaign_dispatch.dispatch_campaign(session, _settings(), _context(owner_id), uuid.uuid4()))

    assert result["ja_tentados"] == [str(recipient.cliente_id)]
    provider.assert_not_awaited()


def test_more_than_four_recipients_blocks_all_sends(monkeypatch: pytest.MonkeyPatch) -> None:
    owner_id = uuid.uuid4()
    session = MagicMock()
    session.scalar.side_effect = [SimpleNamespace(responsavel_id=owner_id, status="SIMULADA"), uuid.uuid4()]
    session.scalars.side_effect = [[SimpleNamespace(cliente_id=uuid.uuid4()) for _ in range(5)], []]
    monkeypatch.setattr(campaign_dispatch, "enabled", lambda *_args, **_kwargs: None)
    provider = AsyncMock()
    monkeypatch.setattr(campaign_dispatch, "first_contact", provider)

    with pytest.raises(ChannelError, match="quatro destinatários"):
        asyncio.run(campaign_dispatch.dispatch_campaign(session, _settings(), _context(owner_id), uuid.uuid4()))

    provider.assert_not_awaited()


def test_revoked_authorization_blocks_all_sends(monkeypatch: pytest.MonkeyPatch) -> None:
    owner_id = uuid.uuid4()
    session = MagicMock()
    session.scalar.side_effect = [SimpleNamespace(responsavel_id=owner_id, status="SIMULADA"), uuid.uuid4()]
    session.scalars.side_effect = [[SimpleNamespace(cliente_id=uuid.uuid4(), permitido_envio_teste=True)], []]
    session.get.return_value = SimpleNamespace(autorizado_mensagens_teste=False)
    monkeypatch.setattr(campaign_dispatch, "enabled", lambda *_args, **_kwargs: None)
    provider = AsyncMock()
    monkeypatch.setattr(campaign_dispatch, "first_contact", provider)

    with pytest.raises(ChannelError, match="perdeu a autorização"):
        asyncio.run(campaign_dispatch.dispatch_campaign(session, _settings(), _context(owner_id), uuid.uuid4()))

    provider.assert_not_awaited()
