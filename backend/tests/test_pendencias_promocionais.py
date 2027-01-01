import uuid
from types import SimpleNamespace

from app.models import Mensagem
from app.services.pendencias_promocionais import (
    campaign_simulation_block_reason,
    create_for_incoming_message,
    has_open_pending,
)


class FakeSession:
    def __init__(self, scalar_value=None):
        self.added = []
        self.scalar_value = scalar_value

    def add(self, value):
        self.added.append(value)

    def scalar(self, _statement):
        return self.scalar_value


def test_incoming_message_creates_auditable_promotional_pending() -> None:
    client_id, conversation_id, message_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    message = Mensagem(id=message_id, conversa_id=conversation_id, origem_id="ficticia", direcao="ENTRADA", conteudo="Mensagem fictícia")
    session = FakeSession()
    pending = create_for_incoming_message(session, client_id, conversation_id, message)
    assert pending.cliente_id == client_id
    assert pending.conversa_id == conversation_id
    assert pending.mensagem_id == message_id
    assert pending.status == "PENDENTE"
    assert {item.evento for item in session.added if hasattr(item, "evento")} == {"SUSPENSAO_PROMOCIONAL_MENSAGEM_RECEBIDA"}


def test_open_pending_is_an_eligibility_block() -> None:
    assert has_open_pending(FakeSession(True), uuid.uuid4()) is True
    assert has_open_pending(FakeSession(False), uuid.uuid4()) is False


def test_authorized_client_without_other_blocks_is_eligible() -> None:
    client = SimpleNamespace(
        id=uuid.uuid4(),
        ativo=True,
        homologacao=True,
        autorizado_mensagens_teste=True,
        bloqueado=False,
        retencao_promocional=False,
    )
    assert campaign_simulation_block_reason(FakeSession(False), client) is None


def test_open_pending_reports_specific_campaign_block() -> None:
    client = SimpleNamespace(
        id=uuid.uuid4(),
        ativo=True,
        homologacao=True,
        autorizado_mensagens_teste=True,
        bloqueado=False,
        retencao_promocional=False,
    )
    reason = campaign_simulation_block_reason(FakeSession(True), client)
    assert reason is not None
    assert "aguardando revisão promocional" in reason


def test_promotional_retention_reports_specific_campaign_block() -> None:
    client = SimpleNamespace(
        id=uuid.uuid4(),
        ativo=True,
        homologacao=True,
        autorizado_mensagens_teste=True,
        bloqueado=False,
        retencao_promocional=True,
    )
    assert campaign_simulation_block_reason(FakeSession(False), client) == (
        "Contato promocional em retenção. Revise a conversa antes de enviar."
    )
