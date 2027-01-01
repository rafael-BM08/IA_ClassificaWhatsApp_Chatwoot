"""Homologação E10.1.4 com API e PostgreSQL isolados; nunca usar produção."""

import os
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import app

url = os.environ["CENTRAL_AV_TEST_DATABASE_URL"]
assert url.endswith("/central_comercial_av_teste_e10")
assert os.environ["CENTRAL_AV_DATABASE_URL"] == url
engine = create_engine(url)
with engine.connect() as connection:
    assert connection.execute(text("select current_database(), inet_server_addr()::text, inet_server_port()")) .one() == ("central_comercial_av_teste_e10", "127.0.0.1/32", 55432)
    assert connection.execute(text("select version_num from central_av.alembic_version")).scalar() == "0007_retencao_promocional"

run = uuid.uuid4().hex[:8]
admin = TestClient(app)
assert admin.post("/auth/login", json={"token": os.environ["CENTRAL_AV_ADMIN_TOKEN"]}).status_code == 200
admin.headers["X-CSRF-Token"] = admin.cookies["ccav_csrf"]


def request(method: str, path: str, data: dict | None = None, expected: int | None = None):
    response = admin.request(method, path, json=data)
    if expected is not None:
        assert response.status_code == expected, response.text
    return response.json() if response.status_code < 400 else response.status_code


vendor = request("POST", "/api/usuarios", {"nome": f"Vendedor E1014 {run}", "email": f"e1014-v-{run}@example.invalid", "nome_usuario": f"e1014_v_{run}", "password": "Ficticia8!", "tipo_usuario": "VENDEDOR"}, 201)
reviewer = request("POST", "/api/usuarios", {"nome": f"Administrador E1014 {run}", "email": f"e1014-a-{run}@example.invalid", "nome_usuario": f"e1014_a_{run}", "password": "Ficticia8!", "tipo_usuario": "ADMINISTRADOR"}, 201)
reviewer_client = TestClient(app)
assert reviewer_client.post("/auth/login", json={"username": reviewer["nome_usuario"], "password": "Ficticia8!"}).status_code == 200
reviewer_client.headers["X-CSRF-Token"] = reviewer_client.cookies["ccav_csrf"]
vendor_client = TestClient(app)
assert vendor_client.post("/auth/login", json={"username": vendor["nome_usuario"], "password": "Ficticia8!"}).status_code == 200
vendor_client.headers["X-CSRF-Token"] = vendor_client.cookies["ccav_csrf"]
product = request("POST", "/api/produtos", {"codigo": f"E1014-{run}", "descricao": "Produto fictício E10.1.4", "unidade_embalagem": "CX", "preco_referencia": "10.00"}, 201)
clients = [request("POST", "/api/clientes", {"nome": f"Cliente E1014 {run} {index}", "telefone_e164": f"119{int(run, 16) % 100000000:08d}{index}", "autorizado_mensagens_teste": True}, 201) for index in range(3)]
campaign = request("POST", "/api/campanhas", {"nome": f"Campanha E1014 {run}", "mensagem": "Oferta simulada E10.1.4"}, 201)
request("POST", f"/api/campanhas/{campaign['id']}/itens", {"produto_id": product["id"]}, 201)
for client in clients:
    request("POST", f"/api/campanhas/{campaign['id']}/destinatarios", {"cliente_id": client["id"]}, 201)
request("POST", f"/api/campanhas/{campaign['id']}/simular", expected=200)
conversations = request("GET", "/api/conversas", expected=200)
conversation_ids = [next(item["id"] for item in conversations if item["cliente_id"] == client["id"]) for client in clients]


def classify(index: int, content: str):
    message = request("POST", f"/api/conversas/{conversation_ids[index]}/mensagens", {"origem_id": f"e1014-{run}-{uuid.uuid4()}", "direcao": "ENTRADA", "conteudo": content}, 201)
    return request("POST", f"/api/conversas/{conversation_ids[index]}/classificar", {"mensagem_id": message["id"]}, 200)


explicit = classify(0, "Retira meu número da divulgação.")
assert explicit["categoria"] == "NAO_CONTATAR"
suspected = classify(1, "Não quero mais")
assert suspected["requer_revisao"] is True
human = classify(2, "Me encaminha para um atendente.")
assert human["categoria"] == "SOLICITOU_HUMANO"
assert vendor_client.post(f"/api/conversas/{conversation_ids[2]}/assumir").status_code == 200
assert vendor_client.post(f"/api/conversas/{conversation_ids[2]}/finalizar").status_code == 200

future = request("POST", "/api/campanhas", {"nome": f"Campanha retenção E1014 {run}", "mensagem": "Oferta simulada"}, 201)
request("POST", f"/api/campanhas/{future['id']}/itens", {"produto_id": product["id"]}, 201)
assert request("POST", f"/api/campanhas/{future['id']}/destinatarios", {"cliente_id": clients[0]["id"]}) == 422
assert request("POST", f"/api/campanhas/{future['id']}/destinatarios", {"cliente_id": clients[1]["id"]}) == 422
queue_response = reviewer_client.get("/api/conversas/revisao")
assert queue_response.status_code == 200, queue_response.text
queue = queue_response.json()
assert any(item["id"] == suspected["id"] for item in queue)
review_response = reviewer_client.post(f"/api/conversas/{conversation_ids[1]}/classificacoes/{suspected['id']}/revisar", json={"categoria_corrigida": "SEM_INTERESSE", "versao_base": 0, "justificativa": "Suspeita descartada em homologação", "encaminhar_humano": False})
assert review_response.status_code == 200, review_response.text
review = review_response.json()
assert review["versao"] == 1
assert reviewer_client.post(f"/api/conversas/{conversation_ids[1]}/classificacoes/{suspected['id']}/revisar", json={"categoria_corrigida": "INDEFINIDO", "versao_base": 0, "justificativa": "Revisão desatualizada", "encaminhar_humano": False}).status_code == 409
assert request("POST", f"/api/campanhas/{future['id']}/destinatarios", {"cliente_id": clients[1]["id"]}, 201)["status"] == "selecionado"

with engine.connect() as connection:
    rows = connection.execute(text("""
        select bloqueado, retencao_promocional, retencao_classificacao_id
        from central_av.clientes where id = :id
    """), {"id": clients[1]["id"]}).one()
    assert rows == (False, False, None)
    event_names = set(connection.execute(text("select evento from central_av.historico_eventos where conversa_id = :id"), {"id": conversation_ids[1]}).scalars())
    assert {"RETENCAO_PROMOCIONAL_SUSPEITA", "RETENCAO_PROMOCIONAL_LIBERADA"} <= event_names
    print("POSTGRES", {"explicit_blocked": connection.execute(text("select bloqueado from central_av.clientes where id=:id"), {"id": clients[0]["id"]}).scalar(), "suspicion_released": rows, "events": sorted(event_names)})
print("E10_1_4_OK", {"explicit": explicit["categoria"], "suspected": suspected["categoria"], "human": human["categoria"], "review_version": review["versao"]})
