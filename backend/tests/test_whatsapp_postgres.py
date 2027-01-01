"""Integração HTTP e PostgreSQL: somente role mínima/banco isolado; Meta sempre mock."""

import asyncio
import hashlib
import hmac
import json
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.api import whatsapp as endpoints
from app.api.security import SessionContext
from app.config import Settings
from app.db.session import get_session
from app.integrations.whatsapp import MetaProvider
from app.main import app
from app.models import (
    ClassificacaoIA,
    Cliente,
    Conversa,
    Mensagem,
    PendenciaPromocional,
    Usuario,
)
from app.models.entities import WhatsAppEnvio, WhatsAppEvento
from app.repositories.whatsapp import WhatsAppRepository
from app.schemas.conversations import WhatsAppAuthorizationCreate
from app.services import whatsapp as service
from app.services.users import hash_password

URL = os.environ.get("CENTRAL_AV_TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(
    not URL, reason="requer banco PostgreSQL isolado explícito"
)


@pytest.fixture(scope="module")
def database():
    assert "@127.0.0.1:55432/central_comercial_av_teste_e10" in URL
    engine = create_engine(URL, pool_size=8)
    with Session(engine) as db:
        WhatsAppRepository(db).assert_isolated_role()
        assert (
            db.execute(
                text("select version_num from central_av.alembic_version")
            ).scalar()
            == "0012_recibos_auditoria"
        )
        users = []
        run = uuid.uuid4().hex[:8]
        password_hash = hash_password("Ficticia8!")
        for name, role in [
            ("admin", "ADMINISTRADOR"),
            ("seller", "VENDEDOR"),
            ("other", "VENDEDOR"),
        ]:
            user = Usuario(
                nome=f"E104 {name} {run}",
                email=f"{name}-{run}@example.invalid",
                nome_usuario=f"e104_{name}_{run}",
                senha_hash=password_hash,
                tipo_usuario=role,
            )
            db.add(user)
            db.flush()
            users.append((str(user.id), user.nome_usuario))
        db.commit()
    yield engine, users
    engine.dispose()


@pytest.fixture
def case(database, monkeypatch):
    engine, users = database
    run = uuid.uuid4().hex[:8]
    phone = f"+55119{int(run, 16) % 100000000:08d}"
    with Session(engine) as db:
        client = Cliente(
            nome=f"Cliente ficticio E104 {run}",
            telefone_e164=phone,
            autorizado_mensagens_teste=True,
        )
        db.add(client)
        db.commit()
        client_id = client.id
    s = Settings(
        database_url=URL,
        database_name="central_comercial_av_teste_e10",
        whatsapp_enabled=True,
        whatsapp_provider="SIMULADO",
        whatsapp_allowed_numbers=[phone],
        whatsapp_app_secret="secret-ficticio",
        whatsapp_verify_token="verify-ficticio",
        whatsapp_waba_id="conta-ficticia",
        whatsapp_phone_number_id="numero-ficticio",
        ollama_endpoint="http://127.0.0.1:1",
        ollama_timeout=0.1,
    )
    monkeypatch.setattr(endpoints, "get_settings", lambda: s)

    def session():
        with Session(engine, expire_on_commit=False, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_session] = session
    clients = []
    for _, username in users:
        c = TestClient(app, base_url="https://testserver")
        assert (
            c.post(
                "/auth/login", json={"username": username, "password": "Ficticia8!"}
            ).status_code
            == 200
        )
        c.headers["X-CSRF-Token"] = c.cookies["ccav_csrf"]
        clients.append(c)
    yield engine, s, phone, client_id, clients, users
    for c in clients:
        c.close()
    app.dependency_overrides.clear()


def webhook(
    c,
    s,
    phone,
    content="Quero falar com um vendedor.",
    external=None,
    timestamp=None,
    statuses=None,
):
    value = {
        "messaging_product": "whatsapp",
        "metadata": {"phone_number_id": s.whatsapp_phone_number_id},
    }
    if statuses is None:
        value["messages"] = [
            {
                "from": phone.lstrip("+"),
                "id": external or "wamid." + uuid.uuid4().hex,
                "timestamp": str(timestamp or int(time.time())),
                "type": "text",
                "text": {"body": content},
            }
        ]
    else:
        value["statuses"] = statuses
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": s.whatsapp_waba_id,
                "changes": [{"field": "messages", "value": value}],
            }
        ],
    }
    body = json.dumps(payload).encode()
    signature = (
        "sha256="
        + hmac.new(s.whatsapp_app_secret.encode(), body, hashlib.sha256).hexdigest()
    )
    return c.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"X-Hub-Signature-256": signature, "Content-Type": "application/json"},
    )


def conversation(engine, client_id):
    with Session(engine) as db:
        return db.scalar(select(Conversa.id).where(Conversa.cliente_id == client_id))


def drain(client):
    for count in range(500):
        response = client.post("/api/whatsapp/processar-pendente")
        assert response.status_code == 200, response.text
        if not response.json()["processado"]:
            return count
    raise AssertionError("Fila não drenou")


def prepare_attendance(case, real=False):
    engine, s, phone, client_id, clients, _users = case
    if real:
        s.whatsapp_provider = "META"
        s.whatsapp_live_authorized = True
        s.whatsapp_external_backup_verified = True
        s.whatsapp_external_send_enabled = True
    assert webhook(clients[0], s, phone).status_code == 200
    drain(clients[0])
    cid = conversation(engine, client_id)
    for _ in range(50):
        with Session(engine) as db:
            classified = db.scalar(
                select(WhatsAppEvento.id)
                .join(Mensagem, Mensagem.id == WhatsAppEvento.mensagem_id)
                .where(Mensagem.conversa_id == cid, WhatsAppEvento.tipo == "ENTRADA", WhatsAppEvento.estado == "CLASSIFICADA")
            )
        if classified:
            break
        time.sleep(0.1)
    assert classified, "evento fictício não foi classificado"
    assert clients[1].post(f"/api/conversas/{cid}/assumir").status_code == 200
    return cid


def test_webhook_challenge_signature_and_https(case):
    _, s, phone, _, clients, _ = case
    c = clients[0]
    params = {
        "hub.mode": "subscribe",
        "hub.verify_token": s.whatsapp_verify_token,
        "hub.challenge": "12345",
    }
    r = c.get("/webhooks/whatsapp", params=params)
    assert r.status_code == 200 and r.text == "12345"
    params["hub.verify_token"] = "errado"
    assert c.get("/webhooks/whatsapp", params=params).status_code == 403
    assert (
        c.post(
            "/webhooks/whatsapp",
            content=b"{}",
            headers={"X-Hub-Signature-256": "sha256=wrong"},
        ).status_code
        == 403
    )
    assert (
        c.post("http://testserver/webhooks/whatsapp", content=b"{}").status_code == 400
    )
    assert webhook(c, s, phone).status_code == 200


def test_incoming_pending_precedes_ai_and_human_classification(case):
    engine, s, phone, client_id, clients, _ = case
    assert webhook(clients[0], s, phone).status_code == 200
    cid = conversation(engine, client_id)
    with Session(engine) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(PendenciaPromocional)
                .where(PendenciaPromocional.conversa_id == cid)
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ClassificacaoIA)
                .where(ClassificacaoIA.conversa_id == cid)
            )
            == 0
        )
    assert drain(clients[0]) >= 1
    with Session(engine) as db:
        assert db.get(Conversa, cid).estado == "AGUARDANDO_HUMANO"
        assert (
            db.scalar(
                select(ClassificacaoIA.categoria).where(
                    ClassificacaoIA.conversa_id == cid
                )
            )
            == "SOLICITOU_HUMANO"
        )
        assert (
            db.scalar(
                select(PendenciaPromocional.status).where(
                    PendenciaPromocional.conversa_id == cid
                )
            )
            == "PENDENTE"
        )
    assert clients[1].post(f"/api/conversas/{cid}/assumir").status_code == 200
    assert clients[1].get(f"/api/conversas/{cid}/mensagens").status_code == 200


def test_duplicate_concurrent_messages_are_persistent(case):
    engine, s, phone, client_id, clients, _ = case
    external = "wamid.concurrent." + uuid.uuid4().hex
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(
            pool.map(
                lambda _: webhook(clients[0], s, phone, external=external), range(2)
            )
        )
    assert [r.status_code for r in rows] == [200, 200]
    assert sum(r.json()["recebidos"] for r in rows) == 1
    with Session(engine) as db:
        cid = conversation(engine, client_id)
        assert (
            db.scalar(
                select(func.count())
                .select_from(Mensagem)
                .where(Mensagem.conversa_id == cid)
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(PendenciaPromocional)
                .where(PendenciaPromocional.conversa_id == cid)
            )
            == 1
        )
    # Nova instância HTTP não usa cache em memória para deduplicar.
    fresh = TestClient(app, base_url="https://testserver")
    assert webhook(fresh, s, phone, external=external).json()["recebidos"] == 0


def test_unknown_sender_does_not_create_client(case):
    engine, s, _, _, clients, _ = case
    with Session(engine) as db:
        before = db.scalar(select(func.count()).select_from(Cliente))
    assert webhook(clients[0], s, "+5511000000000").json()["recebidos"] == 0
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Cliente)) == before


def test_ollama_failure_keeps_message_pending_for_human(case):
    engine, s, phone, client_id, clients, _ = case
    assert (
        webhook(
            clients[0],
            s,
            phone,
            content="Consulta ficticia E104 sobre expediente comercial local.",
        ).status_code
        == 200
    )
    assert drain(clients[0]) >= 1
    with Session(engine) as db:
        cid = conversation(engine, client_id)
        classification = db.scalar(
            select(ClassificacaoIA).where(ClassificacaoIA.conversa_id == cid)
        )
        assert (
            classification.categoria == "INDEFINIDO" and classification.requer_revisao
        )
        assert classification.resposta_bruta == "ollama:unavailable"
        assert (
            db.scalar(
                select(PendenciaPromocional.status).where(
                    PendenciaPromocional.conversa_id == cid
                )
            )
            == "PENDENTE"
        )


def test_opt_out_blocks_client_even_without_meta_send(case):
    engine, s, phone, client_id, clients, _ = case
    assert (
        webhook(
            clients[0], s, phone, content="Não quero receber mais mensagens."
        ).status_code
        == 200
    )
    assert drain(clients[0]) >= 1
    with Session(engine) as db:
        assert db.get(Cliente, client_id).bloqueado
        assert (
            db.get(Conversa, conversation(engine, client_id)).estado == "NAO_CONTATAR"
        )


def test_manual_simulated_send_status_and_idempotency(case):
    engine, s, phone, _, clients, _ = case
    cid = prepare_attendance(case)
    payload = {
        "conversa_id": str(cid),
        "chave": str(uuid.uuid4()),
        "conteudo": "Resposta ficticia individual",
        "confirmar": True,
    }
    assert (
        clients[2].post("/api/whatsapp/enviar-texto", json=payload).status_code == 403
    )
    first = clients[1].post("/api/whatsapp/enviar-texto", json=payload)
    assert first.status_code == 200, first.text
    assert first.json()["modo"] == "SIMULADA"
    assert (
        clients[1].post("/api/whatsapp/enviar-texto", json=payload).json()["id"]
        == first.json()["id"]
    )
    with Session(engine) as db:
        external = db.scalar(
            select(WhatsAppEnvio.externo_id).where(
                WhatsAppEnvio.chave == payload["chave"]
            )
        )
    now = str(int(time.time()))
    status = [{"id": external, "status": "delivered", "timestamp": now}]
    assert webhook(clients[0], s, phone, statuses=status + status).json() == {
        "recebidos": 1,
        "ignorados": 1,
    }
    assert webhook(clients[0], s, phone, statuses=status).json()["recebidos"] == 0
    assert (
        webhook(
            clients[0],
            s,
            phone,
            statuses=[{"id": external, "status": "sent", "timestamp": now}],
        ).status_code
        == 200
    )
    with Session(engine) as db:
        msg = db.get(Mensagem, uuid.UUID(first.json()["id"]))
        assert msg.modo == "SIMULADA" and msg.status_envio == "SIMULADA_ENTREGUE"
    assert clients[1].post(f"/api/conversas/{cid}/finalizar").status_code == 200


def test_concurrent_manual_send_reserves_only_once(case):
    engine, _, _, _, clients, _ = case
    cid = prepare_attendance(case)
    payload = {
        "conversa_id": str(cid),
        "chave": str(uuid.uuid4()),
        "conteudo": "Concorrencia ficticia",
        "confirmar": True,
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(
            pool.map(
                lambda _: (
                    clients[1]
                    .post("/api/whatsapp/enviar-texto", json=payload)
                    .status_code
                ),
                range(2),
            )
        )
    assert 200 in statuses and set(statuses) <= {200, 409}
    with Session(engine) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(WhatsAppEnvio)
                .where(WhatsAppEnvio.chave == payload["chave"])
            )
            == 1
        )


def test_send_guards_consent_allowlist_block_and_window(case):
    engine, s, _, client_id, clients, _ = case
    cid = prepare_attendance(case)
    payload = {
        "conversa_id": str(cid),
        "chave": str(uuid.uuid4()),
        "conteudo": "Resposta ficticia",
        "confirmar": False,
    }
    assert (
        clients[1].post("/api/whatsapp/enviar-texto", json=payload).status_code == 422
    )
    payload["confirmar"] = True
    allowed = s.whatsapp_allowed_numbers
    s.whatsapp_allowed_numbers = []
    assert (
        clients[1].post("/api/whatsapp/enviar-texto", json=payload).status_code == 403
    )
    s.whatsapp_allowed_numbers = allowed
    with Session(engine) as db:
        db.get(Cliente, client_id).bloqueado = True
        db.commit()
    assert (
        clients[1].post("/api/whatsapp/enviar-texto", json=payload).status_code == 403
    )
    with Session(engine) as db:
        db.get(Cliente, client_id).bloqueado = False
        db.get(Cliente, client_id).autorizado_mensagens_teste = False
        db.commit()
    assert (
        clients[1].post("/api/whatsapp/enviar-texto", json=payload).status_code == 403
    )
    with Session(engine) as db:
        db.get(Cliente, client_id).autorizado_mensagens_teste = True
        event = db.scalar(
            select(WhatsAppEvento)
            .join(Mensagem, Mensagem.id == WhatsAppEvento.mensagem_id)
            .where(Mensagem.conversa_id == cid)
        )
        event.ocorrido_em = datetime.now(UTC) - timedelta(hours=25)
        db.commit()
    assert (
        clients[1].post("/api/whatsapp/enviar-texto", json=payload).status_code == 409
    )


def test_whatsapp_web_authorization_is_bound_and_single_use(case, monkeypatch):
    engine, settings, phone, _, _clients, users = case
    settings.whatsapp_provider = "WHATSAPP_WEB"
    settings.whatsapp_web_enabled = True
    settings.whatsapp_live_authorized = True
    settings.whatsapp_external_backup_verified = True
    settings.whatsapp_external_send_enabled = True
    conversation_id = prepare_attendance(case)
    admin = SessionContext(
        user_id=users[0][0], username=users[0][1], name=None, role="ADMINISTRADOR"
    )
    seller = SessionContext(
        user_id=users[1][0], username=users[1][1], name=None, role="VENDEDOR"
    )
    seller_id = uuid.UUID(users[1][0])
    content = "Olá! Esta é uma mensagem de teste da Central Comercial."
    payload = WhatsAppAuthorizationCreate(
        conversa_id=conversation_id,
        vendedor_id=seller_id,
        destinatario_e164=phone,
        conteudo=content,
    )

    with Session(engine) as db:
        authorization = service.create_send_authorization(db, settings, admin, payload)
        assert authorization.conteudo_sha256 == hashlib.sha256(content.encode()).hexdigest()
        assert authorization.expira_em > datetime.now(UTC)

        class FakeWhatsAppWebProvider:
            def __init__(self, _settings):
                pass

            async def send_text(self, destination, text_content):
                assert destination == phone
                assert text_content == content
                return SimpleNamespace(
                    external_id="wa-test-authorization-" + uuid.uuid4().hex,
                    state="ACEITO_API",
                )

        monkeypatch.setattr(service, "WhatsAppWebProvider", FakeWhatsAppWebProvider)
        message = asyncio.run(
            service.send_manual(
                db,
                settings,
                seller,
                conversation_id,
                uuid.uuid4(),
                content,
                True,
                authorization.id,
            )
        )
        db.refresh(authorization)
        assert message.status_envio == "ACEITO_API"
        assert authorization.consumida_em is not None
        entry = db.execute(text("select chave, estado, externo_id from central_av.whatsapp_auditoria_envios where origem_id=:origem"), {"origem": message.origem_id}).one()
        assert entry.estado == "ACEITO_API"
        assert entry.externo_id.startswith("wa-test-authorization-")

        with pytest.raises(service.ChannelError, match="inválida|consumida"):
            asyncio.run(
                service.send_manual(
                    db,
                    settings,
                    seller,
                    conversation_id,
                    uuid.uuid4(),
                    content,
                    True,
                    authorization.id,
                )
            )

        second = service.create_send_authorization(db, settings, admin, payload)
        with pytest.raises(service.ChannelError, match="já existe autorização"):
            service.create_send_authorization(db, settings, admin, payload)
        second.revogada_em = datetime.now(UTC)
        db.commit()


def test_archive_preserves_history_and_requires_responsible(case):
    engine, _settings, _phone, client_id, clients, _users = case
    conversation_id = prepare_attendance(case)
    assert clients[2].post(f"/api/conversas/{conversation_id}/arquivar").status_code == 403
    assert clients[1].post(f"/api/conversas/{conversation_id}/arquivar").status_code == 409
    assert clients[1].post(f"/api/conversas/{conversation_id}/finalizar").status_code == 200
    before = clients[1].get(f"/api/conversas/{conversation_id}/mensagens").json()
    assert clients[1].post(f"/api/conversas/{conversation_id}/arquivar").status_code == 200
    assert clients[1].get(f"/api/conversas/{conversation_id}/mensagens").json() == before
    assert all(item["id"] != str(conversation_id) for item in clients[0].get("/api/conversas").json())
    assert any(item["id"] == str(conversation_id) for item in clients[0].get("/api/conversas?arquivadas=true").json())
    assert clients[1].get("/api/conversas?arquivadas=true").status_code == 403
    with Session(engine) as db:
        archived = db.get(Conversa, conversation_id)
        assert archived.estado == "FINALIZADO" and archived.vendedor_id is not None
        new_conversation = WhatsAppRepository(db).conversation(client_id)
        assert new_conversation.id != conversation_id
        db.rollback()


@pytest.mark.parametrize("failure", [401, "timeout"])
def test_meta_failure_persisted_and_never_retried(case, monkeypatch, failure):
    engine, s, _, _, clients, _ = case
    cid = prepare_attendance(case, real=True)
    s.whatsapp_phone_number_id = "123"
    s.whatsapp_access_token = "token-ficticio"
    s.whatsapp_graph_version = "v99.0"
    calls = []

    def transport(request):
        calls.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("ficticio")
        return httpx.Response(401, json={})

    monkeypatch.setattr(
        service,
        "MetaProvider",
        lambda settings: MetaProvider(settings, httpx.MockTransport(transport)),
    )
    payload = {
        "conversa_id": str(cid),
        "chave": str(uuid.uuid4()),
        "conteudo": "Resposta Meta sem rede real",
        "confirmar": True,
    }
    assert (
        clients[1].post("/api/whatsapp/enviar-texto", json=payload).status_code == 502
    )
    assert (
        clients[1].post("/api/whatsapp/enviar-texto", json=payload).status_code == 409
    )
    assert len(calls) == 1
    with Session(engine) as db:
        assert db.scalar(
            select(WhatsAppEnvio.estado).where(WhatsAppEnvio.chave == payload["chave"])
        ) == ("INCERTO" if failure == "timeout" else "FALHA")


def test_meta_acceptance_and_out_of_order_read_receipt(case, monkeypatch):
    engine, s, phone, _, clients, _ = case
    cid = prepare_attendance(case, real=True)
    s.whatsapp_phone_number_id = "123"
    s.whatsapp_access_token = "token-ficticio"
    s.whatsapp_graph_version = "v99.0"
    external = "wamid.out." + uuid.uuid4().hex
    monkeypatch.setattr(
        service,
        "MetaProvider",
        lambda settings: MetaProvider(
            settings,
            httpx.MockTransport(
                lambda request: httpx.Response(
                    200, json={"messages": [{"id": external}]}
                )
            ),
        ),
    )
    payload = {
        "conversa_id": str(cid),
        "chave": str(uuid.uuid4()),
        "conteudo": "Texto ficticio Meta",
        "confirmar": True,
    }
    sent = clients[1].post("/api/whatsapp/enviar-texto", json=payload)
    assert sent.status_code == 200 and sent.json()["status_envio"] == "ACEITO_API"
    for status in ["read", "delivered", "sent"]:
        assert (
            webhook(
                clients[0],
                s,
                phone,
                statuses=[
                    {
                        "id": external,
                        "status": status,
                        "timestamp": str(int(time.time())),
                    }
                ],
            ).status_code
            == 200
        )
    with Session(engine) as db:
        assert db.get(Mensagem, uuid.UUID(sent.json()["id"])).status_envio == "LIDO"


def test_no_external_authorization_and_http_permissions(case):
    _, s, phone, _, clients, _ = case
    s.whatsapp_provider = "META"
    assert webhook(clients[0], s, phone).status_code == 503
    assert clients[1].post("/api/whatsapp/processar-pendente").status_code == 403
    assert clients[1].get("/auth/me").status_code == 200
    c = TestClient(app, base_url="https://testserver")
    assert c.get("/api/whatsapp/configuracao").status_code == 401


def test_app_role_cannot_ddl_or_migrate(database):
    engine, _ = database
    with Session(engine) as db:
        with pytest.raises(ProgrammingError):
            db.execute(text("CREATE TABLE central_av.e104_forbidden (id int)"))
        db.rollback()
        with pytest.raises(ProgrammingError):
            db.execute(
                text("UPDATE central_av.alembic_version SET version_num=version_num")
            )
        db.rollback()
        with pytest.raises(ProgrammingError):
            db.execute(text("SET ROLE ccav_e104_migrator"))
        db.rollback()


def test_orphan_status_is_linked_after_api_acceptance(case, monkeypatch):
    engine, s, phone, _, clients, _ = case
    cid = prepare_attendance(case, real=True)
    s.whatsapp_phone_number_id = "123"
    s.whatsapp_access_token = "ficticio"
    s.whatsapp_graph_version = "v99.0"
    external = "wamid.early." + uuid.uuid4().hex

    def accepted(request):
        response = webhook(
            clients[0],
            s,
            phone,
            statuses=[
                {
                    "id": external,
                    "status": "delivered",
                    "timestamp": str(int(time.time())),
                }
            ],
        )
        assert response.status_code == 200
        return httpx.Response(200, json={"messages": [{"id": external}]})

    monkeypatch.setattr(
        service,
        "MetaProvider",
        lambda settings: MetaProvider(settings, httpx.MockTransport(accepted)),
    )
    result = clients[1].post(
        "/api/whatsapp/enviar-texto",
        json={
            "conversa_id": str(cid),
            "chave": str(uuid.uuid4()),
            "conteudo": "Teste ordem de eventos",
            "confirmar": True,
        },
    )
    assert result.status_code == 200 and result.json()["status_envio"] == "ENTREGUE"
    with Session(engine) as db:
        event = db.scalar(
            select(WhatsAppEvento).where(WhatsAppEvento.externo_id == external)
        )
        assert event.mensagem_id == uuid.UUID(result.json()["id"])


def test_unsigned_malformed_and_unauthorized_requests_have_no_effect(case):
    _engine, s, phone, _, clients, _ = case
    assert clients[0].post("/webhooks/whatsapp", content=b"{}").status_code == 403
    body = b"{"
    sig = (
        "sha256="
        + hmac.new(s.whatsapp_app_secret.encode(), body, hashlib.sha256).hexdigest()
    )
    assert (
        clients[0]
        .post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sig})
        .status_code
        == 400
    )
    original = s.whatsapp_allowed_numbers
    s.whatsapp_allowed_numbers = []
    assert webhook(clients[0], s, phone).json()["recebidos"] == 0
    s.whatsapp_allowed_numbers = original
    c = clients[1]
    old = c.headers.pop("X-CSRF-Token")
    assert (
        c.post(
            "/api/whatsapp/enviar-texto",
            json={
                "conversa_id": str(uuid.uuid4()),
                "chave": str(uuid.uuid4()),
                "conteudo": "Ficticia",
                "confirmar": True,
            },
        ).status_code
        == 403
    )
    c.headers["X-CSRF-Token"] = old
