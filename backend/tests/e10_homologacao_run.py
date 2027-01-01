"""Execução manual isolada da homologação E10; nunca apontar para o banco operacional."""
import asyncio
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.integrations.ai.ollama import OllamaClassifier
from app.main import app

URL = os.environ["CENTRAL_AV_TEST_DATABASE_URL"]
assert URL.endswith("/central_comercial_av_teste_e10")
assert "@127.0.0.1:55432/" in URL
assert os.environ["CENTRAL_AV_DATABASE_URL"] == URL
engine = create_engine(URL)
with engine.connect() as db:
    identity = db.execute(text("select current_database(), inet_server_addr()::text, inet_server_port()")).one()
    assert identity[0] == "central_comercial_av_teste_e10" and identity[1].startswith("127.0.0.1") and identity[2] == 55432, identity
print("ISOLATION", identity)

run = uuid.uuid4().hex[:8]
password = "Ficticia8!"
admin = TestClient(app)
assert admin.post("/auth/login", json={"token": os.environ["CENTRAL_AV_ADMIN_TOKEN"]}).status_code == 200
admin.headers["X-CSRF-Token"] = admin.cookies["ccav_csrf"]

def req(client, method, path, data=None, expected=None):
    response = client.request(method, path, json=data)
    print(method, path, response.status_code, response.text[:250])
    if expected is not None:
        assert response.status_code == expected, response.text
    return response.json() if response.status_code < 400 else response.status_code

users = []
for i, role in enumerate(("ADMINISTRADOR", "VENDEDOR", "VENDEDOR")):
    user = req(admin, "POST", "/api/usuarios", {"nome": f"E10 Ficticio {i}", "email": f"e10-{run}-{i}@example.invalid", "nome_usuario": f"e10_{run}_{i}", "password": password, "tipo_usuario": role}, 201)
    client = TestClient(app)
    assert client.post("/auth/login", json={"username": user["nome_usuario"], "password": password}).status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies["ccav_csrf"]
    users.append((user, client))
print("AUTH", [req(c, "GET", "/auth/me", expected=200)["tipo_usuario"] for _, c in users])
assert req(users[1][1], "GET", "/api/produtos") == 403
assert req(users[1][1], "POST", "/api/usuarios", {"nome": "X"}) == 403

product = req(admin, "POST", "/api/produtos", {"codigo": f"E10-{run}", "descricao": "Produto ficticio", "unidade_embalagem": "CX", "preco_referencia": "12.00"}, 201)
offer = req(admin, "POST", "/api/ofertas", {"produto_id": product["id"], "preco_promocional": "10.00", "descricao_comercial": "Oferta ficticia"}, 201)
clients = [req(admin, "POST", "/api/clientes", {"nome": f"Cliente E10 {run} {i}", "telefone_e164": f"119{int(run, 16) % 100000000:08d}{i}", "autorizado_mensagens_teste": True}, 201) for i in range(3)]
campaign = req(admin, "POST", "/api/campanhas", {"nome": f"Campanha E10 {run}", "mensagem": "Oferta ficticia"}, 201)
req(admin, "POST", f"/api/campanhas/{campaign['id']}/itens", {"produto_id": product["id"], "oferta_id": offer["id"]}, 201)
req(admin, "POST", f"/api/campanhas/{campaign['id']}/compor", {"mensagem_abertura": "Oferta teste"}, 200)
for client in clients:
    req(admin, "POST", f"/api/campanhas/{campaign['id']}/destinatarios", {"cliente_id": client["id"]}, 201)
req(admin, "POST", f"/api/campanhas/{campaign['id']}/simular", expected=200)
conversations = req(admin, "GET", "/api/conversas", expected=200)
ids = [next(c["id"] for c in conversations if c["cliente_id"] == x["id"]) for x in clients]

def classify(cid, message):
    msg = req(admin, "POST", f"/api/conversas/{cid}/mensagens", {"origem_id": f"e10-{run}-{uuid.uuid4()}", "direcao": "ENTRADA", "conteudo": message}, 201)
    start = time.perf_counter()
    result = req(admin, "POST", f"/api/conversas/{cid}/classificar", {"mensagem_id": msg["id"]}, 200)
    print("CLASSIFY", message, result["categoria"], round((time.perf_counter()-start)*1000), "ms")
    return result

interest = classify(ids[0], "Tenho interesse nesse produto.")
context = req(users[1][1], "GET", f"/api/conversas/{ids[0]}/contexto-comercial", expected=200)
print("CONTEXT", context)
req(admin, "POST", f"/api/conversas/{ids[0]}/encaminhar-humano", {"motivo": "E10 ficticio"}, 200)
human = classify(ids[1], "Quero falar com um vendedor.")
assert human["categoria"] == "SOLICITOU_HUMANO"

def assume(pair):
    return pair[1].post(f"/api/conversas/{ids[1]}/assumir").status_code
with ThreadPoolExecutor(max_workers=2) as pool:
    statuses = list(pool.map(assume, users[1:]))
print("CONCURRENT", statuses)
assert sorted(statuses) == [200, 409]
winner = users[1:][statuses.index(200)]
loser = users[1:][statuses.index(409)]
assert req(loser[1], "POST", f"/api/conversas/{ids[1]}/finalizar") == 403
assert req(admin, "POST", f"/api/conversas/{ids[1]}/classificar", {"mensagem_id": human["mensagem_id"]}) == 409
req(winner[1], "POST", f"/api/conversas/{ids[1]}/finalizar", expected=200)

no_contact = classify(ids[2], "Não quero receber mais mensagens.")
assert no_contact["categoria"] == "NAO_CONTATAR"
print("REVIEW", req(users[0][1], "POST", f"/api/conversas/{ids[0]}/classificacoes/{interest['id']}/revisar", {"categoria_corrigida": "SOLICITOU_HUMANO", "justificativa": "Revisao ficticia E10", "encaminhar_humano": True}, 200))
assert req(users[1][1], "POST", f"/api/conversas/{ids[0]}/classificacoes/{interest['id']}/revisar", {"categoria_corrigida": "INDEFINIDO"}) == 403
next_campaign = req(admin, "POST", "/api/campanhas", {"nome": f"Campanha bloqueio E10 {run}", "mensagem": "Oferta ficticia"}, 201)
req(admin, "POST", f"/api/campanhas/{next_campaign['id']}/itens", {"produto_id": product["id"]}, 201)
print("NO_CONTACT_FUTURE", req(admin, "POST", f"/api/campanhas/{next_campaign['id']}/destinatarios", {"cliente_id": clients[2]["id"]}))

with engine.connect() as db:
    for table in ("usuarios", "clientes", "produtos", "ofertas", "campanhas", "campanha_itens", "campanha_destinatarios", "conversas", "mensagens", "classificacoes_ia", "classificacao_revisoes", "atendimentos", "historico_eventos"):
        print("COUNT", table, db.execute(text(f"select count(*) from central_av.{table}")).scalar())
    print("BLOCKED", db.execute(text("select bloqueado from central_av.clientes where id=:id"), {"id": clients[2]["id"]}).scalar())
    print("ASSIGNMENTS", db.execute(text("select count(*) from central_av.atendimentos where conversa_id=:id"), {"id": ids[1]}).scalar())

messages = ["Tenho interesse nessa oferta.", "Posso falar com um vendedor?", "Qual o preço desse produto?", "Consegue fazer um desconto?", "Não tenho interesse.", "Não me envie mais mensagens.", "Talvez eu compre depois.", "Bom dia!", "Mensagem sem relação com a oferta."]
async def matrix():
    classifier = OllamaClassifier()
    for message in messages:
        started = time.perf_counter()
        answer = await classifier.classify(message, "campanha ficticia E10")
        print("MATRIX", repr(message), answer.category.value, answer.raw_response[:80], round((time.perf_counter()-started)*1000))
asyncio.run(matrix())
