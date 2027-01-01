"""Matriz inédita da E10.1.2; não acessa banco e usa Ollama local real."""

import asyncio
import hashlib
import json
import statistics
import time
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from app.integrations.ai.ollama import OllamaClassifier


@dataclass(frozen=True)
class Case:
    case_id: str
    category: str
    message: str
    acceptable: tuple[str, ...]


def _cases() -> list[Case]:
    groups: dict[str, list[tuple[str, tuple[str, ...]]]] = {
        "SOLICITOU_HUMANO": [
            ("Há alguém do comercial para conversar?", ("SOLICITOU_HUMANO",)), ("Pode colocar minha chamada com vendas?", ("SOLICITOU_HUMANO",)),
            ("Queria atendimento de uma pessoa.", ("SOLICITOU_HUMANO",)), ("Preciso que um consultor fale comigo.", ("SOLICITOU_HUMANO",)),
            ("Me direcione ao time comercial.", ("SOLICITOU_HUMANO",)), ("Um vendedor pode retornar?", ("SOLICITOU_HUMANO",)),
            ("Quero negociar com alguém de verdade.", ("SOLICITOU_HUMANO",)), ("Por favor, encaminhe para atendimento.", ("SOLICITOU_HUMANO",)),
            ("Tem uma pessoa disponível para explicar?", ("SOLICITOU_HUMANO",)), ("Gostaria de falar com gerente comercial.", ("SOLICITOU_HUMANO",)),
            ("Pode conectar meu atendimento a um consultor?", ("SOLICITOU_HUMANO",)), ("Chame alguém da equipe de vendas.", ("SOLICITOU_HUMANO",)),
            ("Quem assume esse atendimento?", ("SOLICITOU_HUMANO",)), ("Preciso de suporte humano para comprar.", ("SOLICITOU_HUMANO",)),
            ("Me põe com o responsável pela conta.", ("SOLICITOU_HUMANO",)), ("Consigo falar diretamente com o comercial?", ("SOLICITOU_HUMANO",)),
            ("Quero que um atendente me responda.", ("SOLICITOU_HUMANO",)), ("Preciso conversar com vendedor da região.", ("SOLICITOU_HUMANO",)),
            ("Transfira essa conversa para um humano.", ("SOLICITOU_HUMANO",)), ("Alguém do time pode retornar hoje?", ("SOLICITOU_HUMANO",)),
        ],
        "SEM_INTERESSE": [
            ("Este item não faz sentido para minha loja.", ("SEM_INTERESSE",)), ("Não vou utilizar esse material.", ("SEM_INTERESSE",)),
            ("Minha empresa não trabalha com essa linha.", ("SEM_INTERESSE",)), ("Vou manter o fornecedor atual.", ("SEM_INTERESSE",)),
            ("Esse preço não cabe no meu orçamento.", ("SEM_INTERESSE",)), ("Não preciso repor isso agora.", ("SEM_INTERESSE",)),
            ("Essa mercadoria não é adequada para nós.", ("SEM_INTERESSE",)), ("Prefiro não fechar essa compra.", ("SEM_INTERESSE",)),
            ("Não tenho interesse em adquirir hoje.", ("SEM_INTERESSE",)), ("Já resolvi essa necessidade.", ("SEM_INTERESSE",)),
            ("Esse lote não atende o que procuro.", ("SEM_INTERESSE",)), ("Não vou seguir com essa proposta.", ("SEM_INTERESSE",)),
            ("Para minha operação isso não serve.", ("SEM_INTERESSE",)), ("Não pretendo comprar esse produto.", ("SEM_INTERESSE",)),
            ("Não é uma oferta que eu aproveitaria.", ("SEM_INTERESSE",)), ("Vou recusar desta vez.", ("SEM_INTERESSE",)),
            ("Não tenho espaço para esse item.", ("SEM_INTERESSE",)), ("Esse produto ficou fora da necessidade.", ("SEM_INTERESSE",)),
            ("Não vou avançar com a cotação.", ("SEM_INTERESSE",)), ("Minha demanda já foi atendida.", ("SEM_INTERESSE",)),
        ],
        "INTERESSADO": [
            ("Consegue informar o valor do fardo?", ("INTERESSADO",)), ("Quero fechar uma quantidade maior.", ("INTERESSADO",)),
            ("Há disponibilidade para retirada?", ("INTERESSADO",)), ("Como fica a condição para revenda?", ("INTERESSADO",)),
            ("Me envie a tabela comercial.", ("INTERESSADO",)), ("Qual prazo para entregar esse item?", ("INTERESSADO",)),
            ("Tenho intenção de comprar ainda hoje.", ("INTERESSADO",)), ("Podemos negociar o lote completo?", ("INTERESSADO",)),
            ("Existe desconto para pagamento à vista?", ("INTERESSADO",)), ("Preciso de orçamento para vinte caixas.", ("INTERESSADO",)),
            ("Quero incluir esse produto no pedido.", ("INTERESSADO",)), ("Me diga se há estoque imediato.", ("INTERESSADO",)),
            ("Essa promoção vale para atacado?", ("INTERESSADO",)), ("Pode separar mercadoria para mim?", ("INTERESSADO",)),
            ("Quero receber uma cotação.", ("INTERESSADO",)),
        ],
        "NAO_CONTATAR": [
            ("Por favor, excluam este telefone das promoções.", ("NAO_CONTATAR",)), ("Não aceito mais publicidade neste número.", ("NAO_CONTATAR",)),
            ("Desative os avisos comerciais para mim.", ("NAO_CONTATAR",)), ("Quero sair do cadastro de divulgação.", ("NAO_CONTATAR",)),
            ("Retirem meu WhatsApp das campanhas.", ("NAO_CONTATAR",)), ("Não autorizo propaganda futura.", ("NAO_CONTATAR",)),
            ("Pode bloquear este contato para ofertas?", ("NAO_CONTATAR",)), ("Não quero nenhum novo envio.", ("NAO_CONTATAR",)),
            ("Apaguem meu número da base promocional.", ("NAO_CONTATAR",)), ("Encerrem as comunicações de marketing.", ("NAO_CONTATAR",)),
            ("Não incluam este telefone em listas.", ("NAO_CONTATAR",)), ("Suspenda os contatos de venda.", ("NAO_CONTATAR",)),
            ("Quero parar de receber anúncios.", ("NAO_CONTATAR",)), ("Removam meus dados das campanhas.", ("NAO_CONTATAR",)),
            ("Não mandem novidades para este contato.", ("NAO_CONTATAR",)),
        ],
        "INDEFINIDO": [
            ("Minha rua está em obra.", ("INDEFINIDO",)), ("Qual é o horário do banco?", ("INDEFINIDO",)),
            ("Recebi uma ligação perdida.", ("INDEFINIDO",)), ("Esse aplicativo travou.", ("INDEFINIDO",)),
            ("Estou aguardando outra entrega.", ("INDEFINIDO",)), ("Você conhece o bairro Centro?", ("INDEFINIDO",)),
            ("Meu cadastro mudou de endereço.", ("INDEFINIDO",)), ("Preciso falar com a portaria.", ("INDEFINIDO",)),
            ("A mensagem apareceu repetida.", ("INDEFINIDO",)), ("Qual foi a data de ontem?", ("INDEFINIDO",)),
            ("Estou em reunião.", ("INDEFINIDO",)), ("O telefone toca e cai.", ("INDEFINIDO",)),
            ("Quem enviou este contato?", ("INDEFINIDO",)), ("Boa noite, tudo certo?", ("INDEFINIDO",)),
            ("Não reconheço esta conversa.", ("INDEFINIDO",)), ("Meu pedido de internet atrasou.", ("INDEFINIDO",)),
            ("Este número mudou de dono.", ("INDEFINIDO",)), ("Estou procurando uma nota fiscal.", ("INDEFINIDO",)),
            ("Onde encontro assistência técnica?", ("INDEFINIDO",)), ("Enviei sem querer.", ("INDEFINIDO",)),
        ],
        "MISTA": [
            ("Não quero este produto, porém preciso de preço para outro.", ("INTERESSADO",)),
            ("Se houver desconto eu compro, caso contrário deixo para depois.", ("INTERESSADO", "INDEFINIDO")),
            ("Não me envie propaganda, mas preciso falar com vendas agora.", ("NAO_CONTATAR",)),
            ("Não preciso hoje, mas talvez compre na próxima semana.", ("INDEFINIDO",)),
            ("Tenho fornecedor, porém quero comparar sua tabela.", ("INTERESSADO",)),
            ("Não gostei da condição, consegue rever para eu fechar?", ("INTERESSADO",)),
            ("Quero cancelar esta cotação e receber outro catálogo.", ("INTERESSADO",)),
            ("Não quero receber mensagens futuras; esta proposta pode ser enviada por e-mail?", ("NAO_CONTATAR",)),
            ("Não vou levar este lote, mas avalio uma versão menor.", ("INTERESSADO",)),
            ("Talvez eu compre se a entrega for rápida.", ("INDEFINIDO", "INTERESSADO")),
        ],
    }
    cases: list[Case] = []
    index = 0
    for category, rows in groups.items():
        for message, acceptable in rows:
            index += 1
            cases.append(Case(f"e1012-{index:03d}", category, message, acceptable))
    assert len(cases) == 100
    return cases


async def main() -> None:
    classifier = OllamaClassifier()
    context = "Campanha: presente\nMensagem promocional: oferta fictícia de catálogo."
    rows: list[dict[str, object]] = []
    for case in _cases():
        started = time.perf_counter()
        result = await classifier.classify(case.message, context)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        origin = "deterministic" if result.raw_response.startswith("deterministic:") else "fallback" if result.raw_response.startswith("ollama:") or result.raw_response.startswith("guard:") else "qwen3"
        rows.append({**asdict(case), "actual": result.category.value, "raw": result.raw_response, "needs_human_review": result.needs_human_review, "origin": origin, "latency_ms": elapsed})
    latencies = [row["latency_ms"] for row in rows]
    metrics = {
        "total": len(rows),
        "correct": sum(row["actual"] in row["acceptable"] for row in rows),
        "by_category": {
            category: {"total": len(subset), "correct": sum(row["actual"] in row["acceptable"] for row in subset), "review": sum(row["needs_human_review"] for row in subset)}
            for category in sorted({row["category"] for row in rows}) if (subset := [row for row in rows if row["category"] == category])
        },
        "origin_counts": dict(Counter(row["origin"] for row in rows)),
        "invalid_or_review": sum(row["needs_human_review"] for row in rows),
        "false_refusal": sum(row["actual"] == "SEM_INTERESSE" and "SEM_INTERESSE" not in row["acceptable"] for row in rows),
        "false_interest": sum(row["actual"] == "INTERESSADO" and "INTERESSADO" not in row["acceptable"] for row in rows),
        "mean_ms": round(statistics.mean(latencies), 2),
        "median_ms": round(statistics.median(latencies), 2),
        "p95_ms": sorted(latencies)[94],
    }
    source_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    classifier_hash = hashlib.sha256(Path("backend/app/integrations/ai/ollama.py").read_bytes()).hexdigest()
    result = {"matrix_hash": source_hash, "classifier_hash": classifier_hash, "metrics": metrics, "cases": rows}
    output = Path("docs/e10_1_2_final_matrix.json")
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"matrix_hash": source_hash, "classifier_hash": classifier_hash, "metrics": metrics, "output": str(output)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
