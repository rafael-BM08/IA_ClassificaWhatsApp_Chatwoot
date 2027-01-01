"""Exclusao de cliente com historico em banco isolado, sem mensageria externa."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session

from app.models import (
    Atendimento,
    Base,
    Campanha,
    CampanhaDestinatario,
    ClassificacaoIA,
    ClassificacaoRevisao,
    Cliente,
    ConsentimentoContato,
    Conversa,
    HistoricoEvento,
    Mensagem,
    PendenciaPromocional,
    Usuario,
    WhatsAppAutorizacao,
    WhatsAppEnvio,
    WhatsAppEvento,
)
from app.services.client_deletion import ClientDeletionConflict, delete_client


def _engine():
    engine = create_engine("sqlite://", execution_options={"schema_translate_map": {"central_av": None}})

    @event.listens_for(engine, "connect")
    def enforce_foreign_keys(connection, _record) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    return engine


def test_deletes_only_selected_client_and_operational_history() -> None:
    engine = _engine()
    now = datetime.now(UTC)
    customer_id, other_id, campaign_id, user_id = (uuid.uuid4() for _ in range(4))
    conversation_id, other_conversation_id = uuid.uuid4(), uuid.uuid4()
    message_id, other_message_id = uuid.uuid4(), uuid.uuid4()
    classification_id = uuid.uuid4()
    delivery_id = uuid.uuid4()

    with Session(engine) as session:
        session.add_all([
            Usuario(id=user_id, nome="Operador ficticio", email="operador@example.test", ativo=True),
            Cliente(id=customer_id, nome="Excluir", telefone_e164="+5511999990001"),
            Cliente(id=other_id, nome="Preservar", telefone_e164="+5511999990002"),
            Campanha(id=campaign_id, nome="Campanha compartilhada", mensagem="Texto ficticio", ativa=False),
        ])
        session.flush()
        session.add_all([
            Conversa(id=conversation_id, cliente_id=customer_id, estado="FINALIZADO"),
            Conversa(id=other_conversation_id, cliente_id=other_id, estado="FINALIZADO"),
            CampanhaDestinatario(campanha_id=campaign_id, cliente_id=customer_id),
            CampanhaDestinatario(campanha_id=campaign_id, cliente_id=other_id),
            ConsentimentoContato(cliente_id=customer_id, permitido=True, origem="teste"),
        ])
        session.flush()
        session.add_all([
            Mensagem(id=message_id, conversa_id=conversation_id, origem_id="origem-excluir", direcao="SAIDA", conteudo="Texto ficticio"),
            Mensagem(id=other_message_id, conversa_id=other_conversation_id, origem_id="origem-preservar", direcao="SAIDA", conteudo="Outro texto"),
            Atendimento(conversa_id=conversation_id, vendedor_id=user_id),
            HistoricoEvento(conversa_id=conversation_id, evento="TESTE", origem="USUARIO"),
            WhatsAppAutorizacao(conversa_id=conversation_id, vendedor_id=user_id, destinatario_e164="+5511999990001", conteudo_sha256="0" * 64, expira_em=now + timedelta(minutes=5)),
        ])
        session.flush()
        session.add_all([
            WhatsAppEnvio(id=delivery_id, chave="envio-excluir", mensagem_id=message_id, provedor="WHATSAPP_WEB", estado="ACEITO_API", externo_id="externo-excluir"),
            WhatsAppEnvio(chave="envio-preservar", mensagem_id=other_message_id, provedor="WHATSAPP_WEB", estado="ACEITO_API", externo_id="externo-preservar"),
            WhatsAppEvento(chave="evento-excluir", externo_id="externo-excluir", tipo="STATUS", estado="LIDO", ocorrido_em=now, mensagem_id=message_id),
            WhatsAppEvento(chave="evento-sem-mensagem", externo_id="externo-excluir", tipo="STATUS", estado="LIDO", ocorrido_em=now),
            WhatsAppEvento(chave="evento-preservar", externo_id="externo-preservar", tipo="STATUS", estado="LIDO", ocorrido_em=now, mensagem_id=other_message_id),
            ClassificacaoIA(id=classification_id, conversa_id=conversation_id, mensagem_id=message_id, categoria="INTERESSE_DETECTADO"),
            PendenciaPromocional(cliente_id=customer_id, conversa_id=conversation_id, mensagem_id=message_id),
        ])
        session.flush()
        session.add(ClassificacaoRevisao(classificacao_id=classification_id, conversa_id=conversation_id, categoria_original="INDEFINIDO", categoria_corrigida="INTERESSE_DETECTADO", responsavel_id=user_id, versao=1))
        session.execute(text("CREATE TABLE whatsapp_auditoria_envios (envio_id TEXT PRIMARY KEY)"))
        session.execute(text("INSERT INTO whatsapp_auditoria_envios (envio_id) VALUES (:id)"), {"id": str(delivery_id)})
        session.commit()

        assert delete_client(session, customer_id)
        assert session.get(Cliente, customer_id) is None
        assert session.get(Conversa, conversation_id) is None
        assert session.get(Mensagem, message_id) is None
        assert session.scalar(select(WhatsAppEvento.id).where(WhatsAppEvento.externo_id == "externo-excluir")) is None
        assert session.scalar(select(WhatsAppEnvio.id).where(WhatsAppEnvio.mensagem_id == message_id)) is None
        assert session.scalar(select(PendenciaPromocional.id).where(PendenciaPromocional.cliente_id == customer_id)) is None
        assert session.scalar(select(CampanhaDestinatario.id).where(CampanhaDestinatario.cliente_id == customer_id)) is None
        assert session.get(Cliente, other_id) is not None
        assert session.get(Mensagem, other_message_id) is not None
        assert session.get(Campanha, campaign_id) is not None
        assert session.scalar(select(WhatsAppEvento.id).where(WhatsAppEvento.externo_id == "externo-preservar")) is not None
        assert session.scalar(text("SELECT COUNT(*) FROM whatsapp_auditoria_envios")) == 1
        assert not delete_client(session, customer_id)
    engine.dispose()


def test_unknown_reference_rolls_back_every_deletion() -> None:
    engine = _engine()
    customer_id, conversation_id = uuid.uuid4(), uuid.uuid4()
    with Session(engine) as session:
        session.add(Cliente(id=customer_id, nome="Teste rollback", telefone_e164="+5511999990003"))
        session.flush()
        session.add(Conversa(id=conversation_id, cliente_id=customer_id, estado="FINALIZADO"))
        session.execute(text("CREATE TABLE vinculo_externo (cliente_id CHAR(32) REFERENCES clientes(id) ON DELETE RESTRICT)"))
        session.execute(text("INSERT INTO vinculo_externo (cliente_id) VALUES (:id)"), {"id": customer_id.hex})
        session.commit()

        with pytest.raises(ClientDeletionConflict):
            delete_client(session, customer_id)
        assert session.get(Cliente, customer_id) is not None
        assert session.get(Conversa, conversation_id) is not None
    engine.dispose()
