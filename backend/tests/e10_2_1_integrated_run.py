"""HTTP real + PostgreSQL isolado; mantém fixtures para homologação no navegador."""
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text

url = os.environ["CENTRAL_AV_TEST_DATABASE_URL"]
assert "@127.0.0.1:55432/central_comercial_av_teste_e10" in url
engine = create_engine(url)
with engine.connect() as db:
    identity = db.execute(text("select current_database(),inet_server_addr()::text,inet_server_port(),(select version_num from central_av.alembic_version)")).one()
    assert identity == ("central_comercial_av_teste_e10", "127.0.0.1/32", 55432, "0008_pendencias_promocionais")
run = uuid.uuid4().hex[:7]
base = os.environ.get("E1021_API_URL", "http://127.0.0.1:8013")
password = os.environ["E1021_TEST_PASSWORD"]


def login(username):
    client = httpx.Client(base_url=base, timeout=30)
    r = client.post("/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = client.cookies["ccav_csrf"]
    return client


admin = login(os.environ["E1021_BOOTSTRAP_ADMIN"])


def call(client, method, path, data=None, expected=200):
    r = client.request(method, path, json=data)
    assert r.status_code == expected, (path, r.status_code, r.text)
    return r.json()


users = {}
for label, role in [("adminA", "ADMINISTRADOR"), ("adminB", "ADMINISTRADOR"), ("sellerA", "VENDEDOR"), ("sellerB", "VENDEDOR")]:
    users[label] = call(admin, "POST", "/api/usuarios", {"nome": f"E1021 {label} {run}", "nome_usuario": f"e1021_{label}_{run}", "email": f"{label}-{run}@example.invalid", "password": password, "tipo_usuario": role}, 201)
a, b, va, vb = [login(users[k]["nome_usuario"]) for k in users]
product = call(a, "POST", "/api/produtos", {"codigo": f"E1021-{run}", "descricao": "Produto ficticio E1021", "unidade_embalagem": "CX", "preco_referencia": "19.90"}, 201)
campaign = call(a, "POST", "/api/campanhas", {"nome": f"Campanha E1021 {run}", "mensagem": "Oferta ficticia E1021"}, 201)
call(a, "POST", f"/api/campanhas/{campaign['id']}/itens", {"produto_id": product['id']}, 201)
clients = []
for i in range(5):
    row = call(a, "POST", "/api/clientes", {"nome": f"E1021 {run} Cliente {i}", "telefone_e164": f"+55119{int(run, 16) % 1000000:06d}{i:02d}", "autorizado_mensagens_teste": True}, 201)
    clients.append(row)
    call(a, "POST", f"/api/campanhas/{campaign['id']}/destinatarios", {"cliente_id": row['id']}, 201)
call(a, "POST", f"/api/campanhas/{campaign['id']}/simular")
convs = {r['cliente_id']: r for r in call(a, "GET", "/api/conversas")}
ids = [convs[c['id']]['id'] for c in clients]
for i, cid in enumerate(ids):
    for n in range(2 if i == 0 else 1):
        call(a, "POST", f"/api/conversas/{cid}/mensagens", {"origem_id": f"e1021-{run}-{i}-{n}", "direcao": "ENTRADA", "conteudo": "Gostaria de atendimento humano nesta simulacao."}, 201)
    call(a, "POST", f"/api/conversas/{cid}/encaminhar-humano", {"motivo": "Homologacao ficticia E1021"})
    if i < 3:
        call(va, "POST", f"/api/conversas/{cid}/assumir")
        call(va, "POST", f"/api/conversas/{cid}/finalizar")


def queue(cid):
    return [r for r in call(a, "GET", "/api/conversas/pendencias-promocionais") if r['conversa_id'] == cid]


def payload(row, decision="RESOLVER"):
    return {"decisao": decision, "justificativa": "Decisao ficticia de homologacao E1021", "versao_base": row['updated_at']}


before = call(a, "GET", f"/api/conversas/{ids[0]}/mensagens")
p, q = queue(ids[0])
path = f"/api/pendencias-promocionais/{p['id']}/resolver"
call(a, "POST", path, payload(p, "MANTER_PENDENTE"))
call(a, "POST", path, payload(p), 409)
p = next(r for r in queue(ids[0]) if r['id'] == p['id'])
with ThreadPoolExecutor(max_workers=2) as pool:
    statuses = sorted(pool.map(lambda c: c.post(path, json=payload(p)).status_code, (a, b)))
assert statuses == [200, 409], statuses
call(a, "POST", path, payload(p), 409)
future = call(a, "POST", "/api/campanhas", {"nome": f"Elegibilidade E1021 {run}", "mensagem": "Simulacao futura"}, 201)
dest = f"/api/campanhas/{future['id']}/destinatarios"
call(a, "POST", dest, {"cliente_id": clients[0]['id']}, 422)
call(a, "POST", f"/api/pendencias-promocionais/{q['id']}/resolver", payload(q))
call(a, "POST", dest, {"cliente_id": clients[0]['id']}, 201)
assert before == call(a, "GET", f"/api/conversas/{ids[0]}/mensagens")
# Confirma bloqueio definitivo, depois resolve uma pendência distinta do mesmo cliente.
r = queue(ids[1])[0]
call(a, "POST", f"/api/pendencias-promocionais/{r['id']}/resolver", payload(r, "CONFIRMAR_NAO_CONTATO"))
# Cliente 2 terá bloqueio definitivo como fixture, antes de resolver sua pendência comum.
with engine.begin() as db:
    db.execute(text("update central_av.clientes set bloqueado=true where id=:id"), {"id": clients[2]['id']})
s = queue(ids[2])[0]
call(a, "POST", f"/api/pendencias-promocionais/{s['id']}/resolver", payload(s))
call(a, "POST", dest, {"cliente_id": clients[2]['id']}, 422)
call(vb, "POST", f"/api/pendencias-promocionais/{s['id']}/resolver", payload(s), 403)
call(vb, "GET", "/api/conversas/pendencias-promocionais", expected=403)
call(vb, "GET", "/api/usuarios", expected=403)
call(vb, "GET", "/auth/me")
assert httpx.get(base + "/api/conversas").status_code == 401
no_csrf = login(users['adminA']['nome_usuario'])
del no_csrf.headers['X-CSRF-Token']
call(no_csrf, "POST", path, payload(p), 403)
# Conversa reservada para navegador: sellerA assume, sellerB disputa enquanto aberta.
with engine.connect() as db:
    states = db.execute(text("select id,estado from central_av.conversas where id=any(cast(:ids as uuid[])) order by id"), {"ids": ids}).fetchall()
    assert sum(row.estado == 'FINALIZADO' for row in states) == 3
    rows = db.execute(text("select status,count(*) from central_av.pendencias_promocionais where conversa_id=any(cast(:ids as uuid[])) group by status"), {"ids": ids}).fetchall()
    assert db.execute(text("select bloqueado from central_av.clientes where id=:id"), {"id": clients[2]['id']}).scalar() is True
result = {"run": run, "identity": list(identity), "users": {k: v['nome_usuario'] for k,v in users.items()}, "conversations": ids, "clients": [c['nome'] for c in clients], "campaign": campaign['id'], "concurrency": statuses, "states": [[str(r[0]),r[1]] for r in states], "pending_counts": [list(r) for r in rows], "http_security": [401,403,409], "history_unchanged": True, "eligibility_after_one": 422, "eligibility_after_all": 201, "permanent_block_after_resolution": True}
Path('../docs/e10_2_1_evidence.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(result, ensure_ascii=False))
