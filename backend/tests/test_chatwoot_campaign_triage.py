from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Base, Campanha, ClassificacaoIA, Cliente, Conversa, Mensagem
from app.services.chatwoot_bridge import pending_inbound_messages


@pytest.mark.parametrize(
    ("campaign_sent", "category", "state", "forwarded"),
    [
        (True, None, "AGUARDANDO_RESPOSTA", False),
        (True, "SEM_INTERESSE", "FINALIZADO", False),
        (True, "INTERESSADO", "INTERESSE_DETECTADO", True),
        (True, "SOLICITOU_HUMANO", "AGUARDANDO_HUMANO", True),
        (False, None, "AGUARDANDO_RESPOSTA", True),
    ],
)
def test_campaign_reply_delivery_gate(campaign_sent, category, state, forwarded):
    engine = create_engine(
        "sqlite://", execution_options={"schema_translate_map": {"central_av": None}}
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        client = Cliente(nome="Teste", telefone_e164="+5500000000000", autorizado_mensagens_teste=True)
        session.add(client)
        session.flush()
        conversation = Conversa(cliente_id=client.id, estado=state)
        session.add(conversation)
        session.flush()
        if campaign_sent:
            campaign = Campanha(nome="Teste", mensagem="Oferta fictícia")
            session.add(campaign)
            session.flush()
            session.add(Mensagem(
                conversa_id=conversation.id, campanha_id=campaign.id, origem_id="oferta",
                conteudo="Oferta fictícia", direcao="SAIDA", modo="WHATSAPP_WEB",
                status_envio="ACEITO_API",
            ))
            session.flush()
        reply = Mensagem(
            conversa_id=conversation.id, origem_id="resposta", conteudo="Resposta fictícia",
            direcao="ENTRADA", modo="WHATSAPP_WEB", status_envio="RECEBIDA",
        )
        session.add(reply)
        session.flush()
        if category:
            session.add(ClassificacaoIA(
                conversa_id=conversation.id, mensagem_id=reply.id, categoria=category,
            ))
        expected = [str(reply.id)] if forwarded else []
        session.commit()
    with patch("app.services.chatwoot_bridge.SessionLocal", return_value=Session(engine)):
        assert [message["central_message_id"] for message in pending_inbound_messages()] == expected
    engine.dispose()
