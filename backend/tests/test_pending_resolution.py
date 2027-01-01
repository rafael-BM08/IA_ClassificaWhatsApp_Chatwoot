import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.services.pendencias_promocionais import PendingResolutionError, resolve_pending


class ResolutionSession:
    def __init__(self, status="PENDENTE", retained_same=False):
        self.version = datetime.now(UTC)
        self.pending = SimpleNamespace(id=uuid.uuid4(), conversa_id=uuid.uuid4(), cliente_id=uuid.uuid4(), mensagem_id=uuid.uuid4(), status=status, updated_at=self.version)
        self.conversation = SimpleNamespace(estado="FINALIZADO")
        self.client = SimpleNamespace(bloqueado=True, retencao_promocional=True, retencao_classificacao_id=uuid.uuid4())
        self.retained = SimpleNamespace(mensagem_id=self.pending.mensagem_id if retained_same else uuid.uuid4())
        self.values = iter([self.pending.conversa_id, self.conversation, self.pending, self.client])
        self.events = []

    def scalar(self, statement):
        return next(self.values)

    def get(self, model, key):
        return self.retained

    def add(self, event):
        self.events.append(event)


@pytest.mark.parametrize("decision,status", [("RESOLVER", "RESOLVIDA"), ("CONFIRMAR_NAO_CONTATO", "BLOQUEADA"), ("MANTER_PENDENTE", "PENDENTE")])
def test_decision_preserves_closed_conversation_and_independent_blocks(decision, status):
    session = ResolutionSession()
    result = resolve_pending(session, session.pending.id, decision, "Justificativa ficticia", uuid.uuid4(), session.version)
    assert result.status == status
    assert session.conversation.estado == "FINALIZADO"
    assert session.client.bloqueado and session.client.retencao_promocional
    assert len(session.events) == 1 and session.events[0].responsavel_id
    assert result.updated_at > session.version


def test_resolution_can_discard_retention_only_for_its_own_message():
    session = ResolutionSession(retained_same=True)
    resolve_pending(session, session.pending.id, "RESOLVER", "Suspeita descartada", uuid.uuid4(), session.version)
    assert session.client.bloqueado
    assert session.client.retencao_promocional is False
    assert session.client.retencao_classificacao_id is None


@pytest.mark.parametrize("status,stale", [("RESOLVIDA", False), ("PENDENTE", True)])
def test_repeated_or_stale_decision_has_no_effect(status, stale):
    session = ResolutionSession(status)
    with pytest.raises(PendingResolutionError):
        resolve_pending(session, session.pending.id, "RESOLVER", "Ficticia", uuid.uuid4(), datetime(2000, 1, 1, tzinfo=UTC) if stale else session.version)
    assert session.events == []
