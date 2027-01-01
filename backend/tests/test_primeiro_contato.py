import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services import whatsapp as service


@pytest.mark.parametrize("case", ["ok", "dinamico", "duplicado", "pendencia", "outro_numero", "outra_oferta", "vendedor", "vendedor_proprio", "campanha_sem_resposta", "manual_sem_resposta"])
def test_primeiro_contato_individual(case, monkeypatch):
    session, repo = MagicMock(), MagicMock(spec=service.WhatsAppRepository)
    client = SimpleNamespace(id=uuid.uuid4(), telefone_e164="+5500000000000", ativo=True,
                             homologacao=True, autorizado_mensagens_teste=True, bloqueado=False,
                             retencao_promocional=False)
    source = SimpleNamespace(id=uuid.uuid4(), campanha_id=uuid.uuid4(), direcao="SAIDA", modo="SIMULADA",
                             conversa_id=uuid.uuid4(), conteudo="Oferta fictícia")
    source.origem_id = f"simulacao:{source.campanha_id}:{client.id}"
    actor = SimpleNamespace(role="VENDEDOR" if case.startswith("vendedor") else "ADMINISTRADOR", user_id=str(uuid.uuid4()))
    session.get.side_effect = lambda model, identifier: (
        source if model is service.Mensagem and identifier == source.id
        else SimpleNamespace(responsavel_id=uuid.UUID(actor.user_id) if case == "vendedor_proprio" else uuid.uuid4()) if model is service.Campanha
        else None
    )
    repo.locked_conversation.return_value = SimpleNamespace(id=source.conversa_id, estado="PROMOCAO_ENVIADA", cliente=client)
    repo.delivery.return_value = case == "duplicado"
    repo.uncertain_delivery.return_value = False
    repo.client.return_value = client
    repo.is_authorized_test_recipient.return_value = case != "outro_numero"
    if case in {"campanha_sem_resposta", "manual_sem_resposta"}:
        session.scalar.side_effect = [None, service.Mensagem(status_envio="LIDO"), None]
    monkeypatch.setattr(service, "WhatsAppRepository", lambda _: repo)
    monkeypatch.setattr(service, "has_open_pending", lambda *_: case == "pendencia")
    deliver = AsyncMock()
    monkeypatch.setattr(service, "_deliver", deliver)
    settings = service.Settings(whatsapp_provider="WHATSAPP_WEB", whatsapp_enabled=True, whatsapp_web_enabled=True,
                                whatsapp_live_authorized=True, whatsapp_external_backup_verified=True,
                                whatsapp_external_send_enabled=True,
                                whatsapp_current_db_test_send_enabled=True,
                                whatsapp_campaign_send_enabled=True,
                                environment="homologacao",
                                database_url="postgresql+psycopg://test@127.0.0.1:5432/test",
                                whatsapp_first_contact_message=None if case == "dinamico" else source.id,
                                whatsapp_allowed_numbers=[] if case == "outro_numero" else [client.telefone_e164])
    attempt = service.first_contact(session, settings, actor, uuid.uuid4() if case == "outra_oferta" else source.id, True,
                                    campaign_dispatch=case == "campanha_sem_resposta")
    if case in {"ok", "dinamico", "vendedor_proprio", "campanha_sem_resposta"}:
        asyncio.run(attempt)
        deliver.assert_awaited_once()
        args = deliver.await_args.args
        assert args[4:7] == (client.telefone_e164, f"primeiro:{source.id}", f"primeiro:{source.id}")
        if case == "campanha_sem_resposta":
            session.scalar.assert_not_called()
    else:
        with pytest.raises(service.ChannelError):
            asyncio.run(attempt)
        deliver.assert_not_awaited()
