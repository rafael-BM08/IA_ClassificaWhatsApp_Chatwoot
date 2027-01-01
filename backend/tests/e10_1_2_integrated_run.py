"""Homologação E10.1.2 somente no PostgreSQL isolado, com Ollama real."""

import asyncio
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.integrations.ai.ollama import OllamaClassifier
from app.main import app
from app.services.classification_examples import corrected_examples

URL = os.environ["CENTRAL_AV_TEST_DATABASE_URL"]
assert URL.endswith("/central_comercial_av_teste_e10")
assert "@127.0.0.1:55432/" in URL
assert os.environ["CENTRAL_AV_DATABASE_URL"] == URL
engine = create_engine(URL)
with engine.connect() as connection:
    identity = connection.execute(text("select current_database(), inet_server_addr()::text, inet_server_port()")).one()
assert identity == ("central_comercial_av_teste_e10", "127.0.0.1/32", 55432), identity
print("ISOLATION", identity)

run = uuid.uuid4().hex[:8]
password = "Ficticia8!"


def request(client: TestClient, method: str, path: str, data: dict[str, object] | None = None, expected: int | None = None) -> dict[str, object] | list[object] | int:
    response = client.request(method, path, json=data)
    if expected is not None:
        assert response.status_code == expected, response.text
    return response.json() if response.status_code < 400 else response.status_code


def client_for(username: str, password_value: str) -> TestClient:
    client = TestClient(app)
    assert client.post("/auth/login", json={"username": username, "password": password_value}).status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies["ccav_csrf"]
    return client


legacy_admin = TestClient(app)
assert legacy_admin.post("/auth/login", json={"token": os.environ["CENTRAL_AV_ADMIN_TOKEN"]}).status_code == 200
legacy_admin.headers["X-CSRF-Token"] = legacy_admin.cookies["ccav_csrf"]
admin_user = request(legacy_admin, "POST", "/api/usuarios", {
    "nome": f"Administrador E1012 {run}", "email": f"e1012-admin-{run}@example.invalid",
    "nome_usuario": f"e1012_admin_{run}", "password": password, "tipo_usuario": "ADMINISTRADOR",
}, 201)
vendor_user = request(legacy_admin, "POST", "/api/usuarios", {
    "nome": f"Vendedor E1012 {run}", "email": f"e1012-vendor-{run}@example.invalid",
    "nome_usuario": f"e1012_vendor_{run}", "password": password, "tipo_usuario": "VENDEDOR",
}, 201)
admin = client_for(admin_user["nome_usuario"], password)
vendor = client_for(vendor_user["nome_usuario"], password)

customer = request(legacy_admin, "POST", "/api/clientes", {
    "nome": f"Cliente E1012 {run}", "telefone_e164": f"119{int(run, 16) % 100000000:08d}", "autorizado_mensagens_teste": True,
}, 201)
conversation = request(legacy_admin, "POST", "/api/conversas", {"cliente_id": customer["id"]}, 201)
conversation_id = conversation["id"]


def add_and_classify(content: str) -> tuple[dict[str, object], dict[str, object]]:
    message = request(legacy_admin, "POST", f"/api/conversas/{conversation_id}/mensagens", {
        "origem_id": f"e1012-{run}-{uuid.uuid4()}", "direcao": "ENTRADA", "conteudo": content,
    }, 201)
    classification = request(legacy_admin, "POST", f"/api/conversas/{conversation_id}/classificar", {"mensagem_id": message["id"]}, 200)
    return message, classification


original_message, original = add_and_classify("Nao quero oferta")
revision = request(admin, "POST", f"/api/conversas/{conversation_id}/classificacoes/{original['id']}/revisar", {
    "categoria_corrigida": "SEM_INTERESSE", "justificativa": "Exemplo fictício de recusa comercial", "encaminhar_humano": False,
}, 200)
assert request(vendor, "POST", f"/api/conversas/{conversation_id}/classificacoes/{original['id']}/revisar", {
    "categoria_corrigida": "SEM_INTERESSE", "justificativa": "Tentativa não autorizada", "encaminhar_humano": False,
}) == 403

with engine.connect() as connection:
    row = connection.execute(text("""
        select c.categoria, r.categoria_original, r.categoria_corrigida, r.versao,
               r.justificativa, r.responsavel_id, r.created_at
        from central_av.classificacoes_ia c
        join central_av.classificacao_revisoes r on r.classificacao_id = c.id
        where c.id = :classification_id
    """), {"classification_id": original["id"]}).one()
assert row[1:] == (original["categoria"], "SEM_INTERESSE", 1, "Exemplo fictício de recusa comercial", uuid.UUID(admin_user["id"]), row[6])
assert row[6] is not None

with engine.connect() as connection:
    from sqlalchemy.orm import Session

    with Session(connection) as session:
        examples = corrected_examples(session, uuid.UUID(conversation_id), "Nao quero oferta")
assert examples == [("nao quero oferta", "SEM_INTERESSE")], examples


async def compare_examples() -> tuple[dict[str, object], dict[str, object]]:
    classifier = OllamaClassifier()
    context = "Campanha: presente\nMensagem promocional: oferta fictícia de catálogo."
    before_started = time.perf_counter()
    without_examples = await classifier.classify("Nao quero oferta", context)
    without_ms = round((time.perf_counter() - before_started) * 1000, 2)
    after_started = time.perf_counter()
    with_examples = await classifier.classify("Nao quero oferta", context, examples)
    with_ms = round((time.perf_counter() - after_started) * 1000, 2)
    return (
        {"category": without_examples.category.value, "raw": without_examples.raw_response, "latency_ms": without_ms},
        {"category": with_examples.category.value, "raw": with_examples.raw_response, "latency_ms": with_ms},
    )


without_example, with_example = asyncio.run(compare_examples())
print("EXAMPLE_COMPARISON", without_example, with_example)

superseding_revision = request(admin, "POST", f"/api/conversas/{conversation_id}/classificacoes/{original['id']}/revisar", {
    "categoria_corrigida": "INDEFINIDO", "versao_base": 1, "justificativa": "Substituição fictícia da revisão vigente", "encaminhar_humano": False,
}, 200)
assert superseding_revision["versao"] == 2
assert request(admin, "POST", f"/api/conversas/{conversation_id}/classificacoes/{original['id']}/revisar", {
    "categoria_corrigida": "SEM_INTERESSE", "versao_base": 1, "justificativa": "Tentativa com versão antiga", "encaminhar_humano": False,
}) == 409
with engine.connect() as connection:
    from sqlalchemy.orm import Session

    with Session(connection) as session:
        assert corrected_examples(session, uuid.UUID(conversation_id), "Nao quero oferta") == []
print("CURRENT_REVIEW", {"version": superseding_revision["versao"], "category": superseding_revision["categoria_corrigida"], "stale_status": 409})

other_customer = request(legacy_admin, "POST", "/api/clientes", {
    "nome": f"Outro Cliente E1012 {run}", "telefone_e164": f"118{int(run, 16) % 100000000:08d}", "autorizado_mensagens_teste": True,
}, 201)
other_conversation = request(legacy_admin, "POST", "/api/conversas", {"cliente_id": other_customer["id"]}, 201)
with engine.connect() as connection:
    from sqlalchemy.orm import Session

    with Session(connection) as session:
        assert corrected_examples(session, uuid.UUID(other_conversation["id"]), "Nao quero oferta") == []

pii_message, pii_classification = add_and_classify("Meu telefone é 11999999999")
request(admin, "POST", f"/api/conversas/{conversation_id}/classificacoes/{pii_classification['id']}/revisar", {
    "categoria_corrigida": "INDEFINIDO", "justificativa": "Mensagem fictícia com dado pessoal", "encaminhar_humano": False,
}, 200)
with engine.connect() as connection:
    from sqlalchemy.orm import Session

    with Session(connection) as session:
        assert corrected_examples(session, uuid.UUID(conversation_id), "Meu telefone é 11999999999") == []

no_contact_message, no_contact = add_and_classify("Não quero receber mais mensagens")
assert no_contact["categoria"] == "NAO_CONTATAR"
assert no_contact["requer_revisao"] is False

# A conversa de auditoria já entrou em NAO_CONTATAR; revisões concorrentes são
# verificadas em outra conversa que mantém estado revisável.
concurrent_customer = request(legacy_admin, "POST", "/api/clientes", {
    "nome": f"Cliente Concorrente E1012 {run}", "telefone_e164": f"117{int(run, 16) % 100000000:08d}", "autorizado_mensagens_teste": True,
}, 201)
concurrent_conversation = request(legacy_admin, "POST", "/api/conversas", {"cliente_id": concurrent_customer["id"]}, 201)
concurrent_message = request(legacy_admin, "POST", f"/api/conversas/{concurrent_conversation['id']}/mensagens", {
    "origem_id": f"e1012-{run}-{uuid.uuid4()}", "direcao": "ENTRADA", "conteudo": "Manda preco",
}, 201)
concurrent_classification = request(legacy_admin, "POST", f"/api/conversas/{concurrent_conversation['id']}/classificar", {"mensagem_id": concurrent_message["id"]}, 200)


def review_once(category: str) -> int:
    client = client_for(admin_user["nome_usuario"], password)
    response = client.post(
        f"/api/conversas/{concurrent_conversation['id']}/classificacoes/{concurrent_classification['id']}/revisar",
        json={"categoria_corrigida": category, "justificativa": f"Revisão concorrente fictícia {category}", "encaminhar_humano": False},
    )
    return response.status_code


with ThreadPoolExecutor(max_workers=2) as pool:
    statuses = sorted(pool.map(review_once, ("SEM_INTERESSE", "INDEFINIDO")))
assert statuses == [200, 409], statuses
with engine.connect() as connection:
    revision_count = connection.execute(text("select count(*) from central_av.classificacao_revisoes where classificacao_id=:classification_id"), {"classification_id": concurrent_classification["id"]}).scalar_one()
assert revision_count == 1, revision_count
print("CONCURRENT_REVIEWS", {"statuses": statuses, "persisted": revision_count})
print("PERSISTED_REVIEW", {"original": row[1], "corrected": row[2], "version": row[3], "responsible": str(row[5]), "created_at": row[6].isoformat()})
