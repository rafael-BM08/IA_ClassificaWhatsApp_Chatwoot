"""Homologação E10.1.5 exclusivamente contra PostgreSQL isolado."""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import app

URL = os.environ["CENTRAL_AV_TEST_DATABASE_URL"]
assert URL.endswith("/central_comercial_av_teste_e10") and os.environ["CENTRAL_AV_DATABASE_URL"] == URL
engine = create_engine(URL)
with engine.connect() as db:
    assert db.execute(text("select current_database(), inet_server_addr()::text, inet_server_port()")) .one() == ("central_comercial_av_teste_e10", "127.0.0.1/32", 55432)
    assert db.execute(text("select version_num from central_av.alembic_version")).scalar() == "0008_pendencias_promocionais"

run = uuid.uuid4().hex[:8]
legacy = TestClient(app)
assert legacy.post("/auth/login", json={"token": os.environ["CENTRAL_AV_ADMIN_TOKEN"]}).status_code == 200
legacy.headers["X-CSRF-Token"] = legacy.cookies["ccav_csrf"]


def call(client, method, path, data=None, expected=None):
    response = client.request(method, path, json=data)
    if expected is not None:
        assert response.status_code == expected, response.text
    return response.json() if response.status_code < 400 else response.status_code


def individual(role, suffix):
    user = call(legacy, "POST", "/api/usuarios", {"nome": f"E1015 {role} {suffix}", "email": f"e1015-{role}-{suffix}@example.invalid", "nome_usuario": f"e1015_{role}_{suffix}", "password": "Ficticia8!", "tipo_usuario": role}, 201)
    client = TestClient(app)
    assert client.post("/auth/login", json={"username": user["nome_usuario"], "password": "Ficticia8!"}).status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies["ccav_csrf"]
    return user, client


admin_a, reviewer_a = individual("ADMINISTRADOR", f"a{run}")
_admin_b, reviewer_b = individual("ADMINISTRADOR", f"b{run}")
_vendor, vendor = individual("VENDEDOR", f"v{run}")
product = call(legacy, "POST", "/api/produtos", {"codigo": f"E1015-{run}", "descricao": "Produto fictício", "unidade_embalagem": "CX", "preco_referencia": "10.00"}, 201)

critical_messages = [
    "Não permito ofertas no meu WhatsApp.", "Parem os avisos de venda para mim.", "Não coloquem meu cadastro em ações comerciais.", "Desliguem as mensagens comerciais deste telefone.", "Meu número não deve receber catálogo.", "Não enviem novos anúncios para mim.", "Cancelem todas as comunicações de oferta.", "Não quero ser procurado para compras.", "Quero encerrar os recados publicitários.", "Interrompam as mensagens de catálogo.", "Saio da lista de comunicação comercial.", "Removam meu registro das listas de oferta.", "Parem de me ligar com vendas.", "Quero desativar alertas promocionais.",
]
clients = [call(legacy, "POST", "/api/clientes", {"nome": f"Cliente E1015 {run} {index}", "telefone_e164": f"119{int(run, 16) % 100000000:08d}{index:02d}", "autorizado_mensagens_teste": True}, 201) for index in range(18)]
campaign = call(legacy, "POST", "/api/campanhas", {"nome": f"Campanha inicial E1015 {run}", "mensagem": "Oferta simulada"}, 201)
call(legacy, "POST", f"/api/campanhas/{campaign['id']}/itens", {"produto_id": product["id"]}, 201)
for client in clients:
    call(legacy, "POST", f"/api/campanhas/{campaign['id']}/destinatarios", {"cliente_id": client["id"]}, 201)
call(legacy, "POST", f"/api/campanhas/{campaign['id']}/simular", expected=200)
conversations = call(legacy, "GET", "/api/conversas", expected=200)
conversation_ids = {item["cliente_id"]: item["id"] for item in conversations}


def incoming(index, content, origin=None):
    client = clients[index]
    return call(legacy, "POST", f"/api/conversas/{conversation_ids[client['id']]}/mensagens", {"origem_id": origin or f"e1015-{run}-{uuid.uuid4()}", "direcao": "ENTRADA", "conteudo": content}, 201)


def token_client():
    client = TestClient(app)
    assert client.post("/auth/login", json={"token": os.environ["CENTRAL_AV_ADMIN_TOKEN"]}).status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies["ccav_csrf"]
    return client


critical_rows = [incoming(index, content) for index, content in enumerate(critical_messages)]
future = call(legacy, "POST", "/api/campanhas", {"nome": f"Campanha bloqueada E1015 {run}", "mensagem": "Oferta simulada"}, 201)
call(legacy, "POST", f"/api/campanhas/{future['id']}/itens", {"produto_id": product["id"]}, 201)
for client in clients[:14]:
    assert call(legacy, "POST", f"/api/campanhas/{future['id']}/destinatarios", {"cliente_id": client["id"]}) == 422
queue = call(reviewer_a, "GET", "/api/conversas/pendencias-promocionais", expected=200)
assert {item["mensagem_id"] for item in queue} >= {row["id"] for row in critical_rows}

# Atendimento humano continua possível mesmo enquanto a promoção está suspensa.
human_message = incoming(14, "Quero falar com um vendedor.")
human_classification = call(legacy, "POST", f"/api/conversas/{conversation_ids[clients[14]['id']]}/classificar", {"mensagem_id": human_message["id"]}, 200)
assert human_classification["categoria"] == "SOLICITOU_HUMANO"
assert vendor.post(f"/api/conversas/{conversation_ids[clients[14]['id']]}/assumir").status_code == 200
assert vendor.post(f"/api/conversas/{conversation_ids[clients[14]['id']]}/finalizar").status_code == 200

# Duas pendências: resolver uma não libera a outra.
first = incoming(15, "Bom dia")
second = incoming(15, "Tenho uma dúvida")
first_classification = call(legacy, "POST", f"/api/conversas/{conversation_ids[clients[15]['id']]}/classificar", {"mensagem_id": first["id"]}, 200)
review = call(reviewer_a, "POST", f"/api/conversas/{conversation_ids[clients[15]['id']]}/classificacoes/{first_classification['id']}/revisar", {"categoria_corrigida": "INDEFINIDO", "versao_base": 0, "justificativa": "Primeira pendência avaliada", "encaminhar_humano": False}, 200)
assert review["versao"] == 1
assert call(legacy, "POST", f"/api/campanhas/{future['id']}/destinatarios", {"cliente_id": clients[15]["id"]}) == 422

# Reprocessar a mesma origem não duplica mensagem nem pendência.
origin = f"e1015-idempotente-{run}"
same_first = incoming(16, "Mensagem idempotente", origin)
same_second = incoming(16, "Mensagem idempotente", origin)
assert same_first["id"] == same_second["id"]

# Duas mensagens diferentes recebidas ao mesmo tempo preservam duas pendências.
parallel_clients = (token_client(), token_client())
parallel_path = f"/api/conversas/{conversation_ids[clients[16]['id']]}/mensagens"
with ThreadPoolExecutor(max_workers=2) as pool:
    parallel_responses = list(pool.map(lambda item: item[0].post(parallel_path, json={"origem_id": f"e1015-paralelo-{run}-{item[1]}", "direcao": "ENTRADA", "conteudo": f"Mensagem concorrente {item[1]}"}), zip(parallel_clients, range(2), strict=True)))
assert sorted(response.status_code for response in parallel_responses) == [201, 201]

# Dois revisores disputam a mesma decisão; só um pode gravar a versão 1.
concurrent = incoming(17, "Mensagem para revisão")
classification = call(legacy, "POST", f"/api/conversas/{conversation_ids[clients[17]['id']]}/classificar", {"mensagem_id": concurrent["id"]}, 200)
path = f"/api/conversas/{conversation_ids[clients[17]['id']]}/classificacoes/{classification['id']}/revisar"
payload = {"categoria_corrigida": "INDEFINIDO", "versao_base": 0, "justificativa": "Conflito controlado", "encaminhar_humano": False}
with ThreadPoolExecutor(max_workers=2) as pool:
    statuses = sorted(pool.map(lambda client: client.post(path, json=payload).status_code, (reviewer_a, reviewer_b)))
assert statuses == [200, 409]

with engine.connect() as db:
    protected = db.execute(text("select count(*) from central_av.pendencias_promocionais where mensagem_id = any(:ids) and status = 'PENDENTE'"), {"ids": [row["id"] for row in critical_rows]}).scalar()
    duplicates = db.execute(text("select count(*) from central_av.pendencias_promocionais where mensagem_id = :id"), {"id": same_first["id"]}).scalar()
    parallel_pending = db.execute(text("select count(*) from central_av.pendencias_promocionais where conversa_id = :id and status = 'PENDENTE'"), {"id": conversation_ids[clients[16]["id"]]}).scalar()
    unresolved = db.execute(text("select count(*) from central_av.pendencias_promocionais where cliente_id = :id and status = 'PENDENTE'"), {"id": clients[15]["id"]}).scalar()
    assert protected == 14 and duplicates == 1 and parallel_pending == 3 and unresolved == 1
    print("POSTGRES", {"critical_pending": protected, "idempotent_pending": duplicates, "parallel_pending": parallel_pending, "second_pending_kept": unresolved, "review_statuses": statuses})
print("E10_1_5_OK", {"critical_protected": len(critical_rows), "human": human_classification["categoria"], "concurrency": statuses})
