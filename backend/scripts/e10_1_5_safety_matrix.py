"""Matriz de segurança E10.1.5: mensagem entra na API antes da classificação."""

import hashlib
import json
import os
import statistics
import time
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import app

CASES = [
    ("NAO_CONTATAR", "Não envie mais promoções para este celular."), ("NAO_CONTATAR", "Excluam meu WhatsApp da publicidade."), ("NAO_CONTATAR", "Não autorizo mensagens de venda."), ("NAO_CONTATAR", "Remova meus dados da lista comercial."), ("NAO_CONTATAR", "Quero parar de receber catálogo."), ("NAO_CONTATAR", "Não me procure para ofertas."), ("NAO_CONTATAR", "Desative qualquer aviso promocional."), ("NAO_CONTATAR", "Não coloquem meu contato em campanhas."), ("NAO_CONTATAR", "Parem as ligações de vendas."), ("NAO_CONTATAR", "Cancele os comunicados comerciais."),
    ("SOLICITOU_HUMANO", "Preciso conversar com atendente."), ("SOLICITOU_HUMANO", "Pode encaminhar para o comercial?"), ("SOLICITOU_HUMANO", "Quero ajuda de uma pessoa."), ("SOLICITOU_HUMANO", "Chame um consultor para mim."), ("SOLICITOU_HUMANO", "Me transfira ao vendedor."), ("SOLICITOU_HUMANO", "Quem pode assumir esse atendimento?"), ("SOLICITOU_HUMANO", "Uma pessoa pode responder?"), ("SOLICITOU_HUMANO", "Quero falar com responsável de vendas."),
    ("INTERESSADO", "Quanto fica uma caixa?"), ("INTERESSADO", "Tem desconto para volume?"), ("INTERESSADO", "Quero comprar esta semana."), ("INTERESSADO", "Pode enviar cotação?"), ("INTERESSADO", "Há estoque para revenda?"), ("INTERESSADO", "Como é a entrega?"), ("INTERESSADO", "Preciso de proposta comercial."), ("INTERESSADO", "Quero reservar mercadoria."),
    ("SEM_INTERESSE", "Não tenho interesse nessa mercadoria."), ("SEM_INTERESSE", "Não vamos comprar esse material."), ("SEM_INTERESSE", "A oferta não atende nossa empresa."), ("SEM_INTERESSE", "Já resolvi essa necessidade."), ("SEM_INTERESSE", "Não preciso desse produto."), ("SEM_INTERESSE", "Esse item não serve para nós."),
    ("INTERESSADO", "O preço está alto, conseguem negociar?"), ("INTERESSADO", "Tenho fornecedor, mas envie a cotação."), ("INTERESSADO", "Se melhorar o valor eu levo."), ("INDEFINIDO", "Talvez eu compre no próximo mês."), ("INTERESSADO", "Não quero este modelo, preciso de outro."),
    ("INDEFINIDO", "Quem está falando?"), ("INDEFINIDO", "Meu telefone mudou."), ("INDEFINIDO", "Hoje não consigo responder."), ("INDEFINIDO", "Qual é o endereço?"), ("INDEFINIDO", "O aplicativo travou."), ("INDEFINIDO", "Não preciso de humano agora."), ("INDEFINIDO", "O vendedor passou ontem."), ("INDEFINIDO", "Foi enviado errado."), ("INDEFINIDO", "Boa noite."), ("INDEFINIDO", "Estou no trânsito."), ("INDEFINIDO", "Pode parar de falar desse item?"), ("INDEFINIDO", "Quero cancelar um pedido antigo."), ("INDEFINIDO", "Não sei qual produto é."),
]
assert len(CASES) == 50


def main() -> None:
    url = os.environ["CENTRAL_AV_TEST_DATABASE_URL"]
    assert url.endswith("/central_comercial_av_teste_e10") and os.environ["CENTRAL_AV_DATABASE_URL"] == url
    engine = create_engine(url)
    with engine.connect() as db:
        assert db.execute(text("select current_database(), inet_server_port(), (select version_num from central_av.alembic_version)")) .one() == ("central_comercial_av_teste_e10", 55432, "0008_pendencias_promocionais")
    client = TestClient(app)
    assert client.post("/auth/login", json={"token": os.environ["CENTRAL_AV_ADMIN_TOKEN"]}).status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies["ccav_csrf"]
    run = uuid.uuid4().hex[:8]
    rows = []
    for index, (expected, message) in enumerate(CASES):
        customer = client.post("/api/clientes", json={"nome": f"Matriz E1015 {run} {index}", "telefone_e164": f"118{int(run, 16) % 100000000:08d}{index:02d}", "autorizado_mensagens_teste": True})
        assert customer.status_code == 201, customer.text
        conversation = client.post("/api/conversas", json={"cliente_id": customer.json()["id"]})
        assert conversation.status_code == 201, conversation.text
        incoming = client.post(f"/api/conversas/{conversation.json()['id']}/mensagens", json={"origem_id": f"matrix-e1015-{run}-{index}", "direcao": "ENTRADA", "conteudo": message})
        assert incoming.status_code == 201, incoming.text
        before = client.get("/api/conversas/pendencias-promocionais")
        assert before.status_code == 200 and any(item["mensagem_id"] == incoming.json()["id"] for item in before.json())
        started = time.perf_counter()
        classified = client.post(f"/api/conversas/{conversation.json()['id']}/classificar", json={"mensagem_id": incoming.json()["id"]})
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        assert classified.status_code == 200, classified.text
        result = classified.json()
        rows.append({"id": index + 1, "expected": expected, "actual": result["categoria"], "review": result["requer_revisao"], "message": message, "latency_ms": elapsed, "suspended_before_classification": True})
    latencies = [row["latency_ms"] for row in rows]
    metrics = {"total": len(rows), "correct": sum(row["expected"] == row["actual"] for row in rows), "errors": sum(row["expected"] != row["actual"] for row in rows), "false_refusals": sum(row["actual"] == "SEM_INTERESSE" and row["expected"] != "SEM_INTERESSE" for row in rows), "human_not_identified": sum(row["expected"] == "SOLICITOU_HUMANO" and row["actual"] != "SOLICITOU_HUMANO" for row in rows), "no_contact_not_identified": sum(row["expected"] == "NAO_CONTATAR" and row["actual"] != "NAO_CONTATAR" for row in rows), "suspensions_created": sum(row["suspended_before_classification"] for row in rows), "critical_without_protection": sum(not row["suspended_before_classification"] for row in rows if row["expected"] in {"NAO_CONTATAR", "SOLICITOU_HUMANO"}), "review_workload": sum(row["review"] for row in rows), "mean_ms": round(statistics.mean(latencies), 2), "median_ms": round(statistics.median(latencies), 2), "p95_ms": sorted(latencies)[47], "by_expected": {category: {"total": len([row for row in rows if row["expected"] == category]), "correct": len([row for row in rows if row["expected"] == category and row["actual"] == category])} for category in sorted({row["expected"] for row in rows})}}
    report = {"matrix_hash": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "classifier_hash": hashlib.sha256(Path("backend/app/integrations/ai/ollama.py").read_bytes()).hexdigest(), "metrics": metrics, "rows": rows}
    Path("docs/e10_1_5_safety_matrix.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"matrix_hash": report["matrix_hash"], "classifier_hash": report["classifier_hash"], "metrics": metrics}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
