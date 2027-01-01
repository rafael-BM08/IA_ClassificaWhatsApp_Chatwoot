"""Regressoes da autorizacao individual sem acesso a banco ou WhatsApp real."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.models import WhatsAppAutorizacao
from app.schemas.conversations import WhatsAppAuthorizationCreate
from app.services import whatsapp


class FakeSession:
    def __init__(self, active=None):
        self.active = active
        self.added = []
        self.commits = 0

    def get(self, model, identity):
        return SimpleNamespace(ativo=True, tipo_usuario="VENDEDOR")

    def scalar(self, query):
        return self.active

    def add(self, item):
        self.added.append(item)

    def flush(self):
        for item in self.added:
            if isinstance(item, WhatsAppAutorizacao) and item.id is None:
                item.id = uuid.uuid4()

    def commit(self):
        self.commits += 1

    def refresh(self, item):
        pass


def setup_authorization(monkeypatch, active=None):
    conversation_id = uuid.uuid4()
    seller_id = uuid.uuid4()
    phone = "+5511999990000"
    conversation = SimpleNamespace(
        id=conversation_id,
        estado="ATENDIMENTO_HUMANO",
        vendedor_id=seller_id,
        cliente=SimpleNamespace(telefone_e164=phone),
    )
    client = SimpleNamespace(
        telefone_e164=phone, ativo=True, homologacao=True,
        autorizado_mensagens_teste=True, bloqueado=False,
    )

    class FakeRepo:
        def __init__(self, session):
            pass

        def locked_conversation(self, identity):
            return conversation

        def client(self, recipient):
            return client

        def is_authorized_test_recipient(self, recipient):
            return True

        def channel_last_incoming(self, identity, mode):
            return SimpleNamespace(ocorrido_em=datetime.now(UTC))

        def lock(self, key):
            pass

        def delivery(self, key):
            return None

        def uncertain_delivery(self, identity):
            return False

    monkeypatch.setattr(whatsapp, "WhatsAppRepository", FakeRepo)
    monkeypatch.setattr(whatsapp, "enabled", lambda *args, **kwargs: None)
    monkeypatch.setattr(whatsapp, "uses_single_recipient_test", lambda settings: True)
    events = []
    monkeypatch.setattr(
        whatsapp, "audit",
        lambda session, conversation, event, actor=None, detail=None: events.append(event),
    )
    session = FakeSession(active)
    settings = Settings(whatsapp_provider="WHATSAPP_WEB", whatsapp_external_send_enabled=True)
    payload = WhatsAppAuthorizationCreate(
        conversa_id=conversation_id, vendedor_id=seller_id,
        destinatario_e164=phone, conteudo="Resposta autorizada",
    )
    return session, settings, payload, conversation, events


def test_admin_reuses_matching_active_authorization(monkeypatch):
    session, settings, payload, conversation, events = setup_authorization(monkeypatch)
    active = WhatsAppAutorizacao(
        id=uuid.uuid4(), conversa_id=conversation.id,
        vendedor_id=conversation.vendedor_id,
        destinatario_e164=payload.destinatario_e164,
        conteudo_sha256=hashlib.sha256(payload.conteudo.encode()).hexdigest(),
        expira_em=datetime.now(UTC) + timedelta(minutes=5),
    )
    session.active = active
    admin = SimpleNamespace(role="ADMINISTRADOR", user_id=str(uuid.uuid4()))

    result = whatsapp.create_send_authorization(session, settings, admin, payload)

    assert result is active
    assert active.revogada_em is None
    assert events == ["WHATSAPP_AUTORIZACAO_REUTILIZADA"]
    assert session.commits == 1


def test_changed_text_revokes_old_authorization_and_creates_new_one(monkeypatch):
    session, settings, payload, conversation, events = setup_authorization(monkeypatch)
    old = WhatsAppAutorizacao(
        id=uuid.uuid4(), conversa_id=conversation.id,
        vendedor_id=conversation.vendedor_id,
        destinatario_e164=payload.destinatario_e164,
        conteudo_sha256=hashlib.sha256(b"Texto anterior").hexdigest(),
        expira_em=datetime.now(UTC) + timedelta(minutes=5),
    )
    session.active = old
    seller = SimpleNamespace(role="VENDEDOR", user_id=str(conversation.vendedor_id))

    result = whatsapp.create_send_authorization(session, settings, seller, payload)

    assert result is not old
    assert old.revogada_em is not None
    assert result.conteudo_sha256 == hashlib.sha256(payload.conteudo.encode()).hexdigest()
    assert events == ["WHATSAPP_AUTORIZACAO_REVOGADA", "WHATSAPP_AUTORIZACAO_CRIADA"]
    assert session.commits == 1


def test_other_seller_cannot_replace_active_authorization(monkeypatch):
    session, settings, payload, _conversation, events = setup_authorization(monkeypatch)
    seller = SimpleNamespace(role="VENDEDOR", user_id=str(uuid.uuid4()))

    with pytest.raises(whatsapp.ChannelError, match="somente o vendedor respons"):
        whatsapp.create_send_authorization(session, settings, seller, payload)

    assert session.commits == 0
    assert not events


def test_admin_can_consume_authorization_tied_to_responsible_seller(monkeypatch):
    session, settings, payload, conversation, events = setup_authorization(monkeypatch)
    authorization = WhatsAppAutorizacao(
        id=uuid.uuid4(), conversa_id=conversation.id,
        vendedor_id=conversation.vendedor_id,
        destinatario_e164=payload.destinatario_e164,
        conteudo_sha256=hashlib.sha256(payload.conteudo.encode()).hexdigest(),
        expira_em=datetime.now(UTC) + timedelta(minutes=5),
    )
    session.active = authorization
    admin = SimpleNamespace(role="ADMINISTRADOR", user_id=str(uuid.uuid4()))
    delivered = []

    async def fake_deliver(*args):
        delivered.append(args)
        return "registered"

    monkeypatch.setattr(whatsapp, "_deliver", fake_deliver)
    operation = whatsapp.send_manual(
        session, settings, admin, conversation.id, uuid.uuid4(),
        payload.conteudo, True, authorization.id,
    )
    with pytest.raises(StopIteration) as completed:
        operation.send(None)
    result = completed.value.value

    assert result == "registered"
    assert authorization.consumida_em is not None
    assert events == ["WHATSAPP_AUTORIZACAO_CONSUMIDA"]
    assert delivered[0][3] is conversation
