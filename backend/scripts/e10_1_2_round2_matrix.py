"""Segunda matriz inédita após a reprovação da rodada E10.1.2 inicial."""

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


def cases() -> list[Case]:
    groups = {
        "SOLICITOU_HUMANO": ["Preciso ser atendido por alguém do comercial.", "Me passe para uma pessoa responsável.", "Existe consultor para tirar uma dúvida?", "Quero conversar com a equipe de vendas.", "Pode encaminhar esta conversa para um atendente?", "Quem do comercial pode retornar?", "Necessito falar com um vendedor.", "Coloque-me em contato com um consultor.", "Uma pessoa pode explicar as condições?", "Peço atendimento humano.", "Tem vendedor livre para me ligar?", "Pode direcionar minha solicitação ao comercial?", "Quero tratar disso com um responsável.", "Alguém pode assumir meu caso?", "Preciso de uma pessoa para negociar.", "Me encaminha para vendas, por gentileza.", "Gostaria de falar com quem cuida das compras.", "Pode chamar o representante?", "Transferem para um atendente humano?", "Quero resposta de um consultor."],
        "SEM_INTERESSE": ["Não vou comprar esta linha.", "Esse item não é útil para minha empresa.", "Não tenho necessidade desse material.", "Vou ficar com a solução atual.", "Essa condição não funciona para nós.", "Não pretendo fazer pedido agora.", "Não quero levar essa mercadoria.", "Minha loja não precisa dessa reposição.", "Esse produto não combina com meu negócio.", "Não vou aceitar essa proposta.", "Não existe demanda para esse artigo.", "Vou deixar essa compra de lado.", "Esta oferta não atende nossa operação.", "Já comprei esse tipo de produto.", "Não tenho orçamento para isso.", "Não quero fechar negócio.", "Esse material não me serve.", "Minha necessidade foi resolvida.", "Não vou aproveitar a promoção.", "Esse produto não entra no meu planejamento."],
        "INTERESSADO": ["Quanto sai o pacote fechado?", "Quero consultar o preço para revenda.", "Tem unidades prontas para entrega?", "Posso fazer pedido para esta semana?", "Me mostre as alternativas de quantidade.", "Como é o pagamento dessa oferta?", "Quero negociar o valor.", "Existe condição para compra em volume?", "Preciso saber o custo da caixa.", "Envie uma proposta para minha empresa.", "Quero confirmar o estoque.", "Há como reservar esse lote?", "Qual desconto conseguem aplicar?", "Gostaria de comprar algumas unidades.", "Pode cotar este material?"],
        "NAO_CONTATAR": ["Remova este número das mensagens comerciais.", "Não desejo receber anúncios novamente.", "Pare com os avisos de promoção.", "Exclua meu contato do mailing.", "Não mande campanhas para este WhatsApp.", "Quero cancelar o recebimento de publicidade.", "Retire este telefone da divulgação.", "Bloqueie qualquer comunicação promocional.", "Não autorizo uso deste número para marketing.", "Apague meus dados da lista de ofertas.", "Interrompa futuras mensagens de venda.", "Não quero ser procurado por promoções.", "Descredencie meu contato das campanhas.", "Chega de propaganda neste telefone.", "Cancele o envio de novidades."],
        "INDEFINIDO": ["Meu computador está lento.", "Perdi a chave de casa.", "Qual é a previsão para amanhã?", "Estou viajando.", "Esse contato caiu na caixa postal.", "Minha impressora não funciona.", "Você recebeu meu documento?", "Qual rua fica perto daí?", "Meu caminhão atrasou.", "Estou sem sinal no celular.", "Essa conversa não era para mim.", "Tenho uma reunião marcada.", "Qual é seu horário de almoço?", "Não lembro onde anotei.", "Meu e-mail parou de receber.", "Preciso atualizar o aplicativo.", "Foi engano, desculpe.", "Estou procurando o suporte técnico.", "Qual é o código da cidade?", "Agora estou ocupado."],
        "MISTA": ["Não preciso desse produto, mas gostaria de cotar outro.", "Se o valor couber no orçamento, quero comprar.", "Não me envie mais propaganda, porém chame um vendedor.", "Não vou comprar este item; talvez compre outro modelo.", "Tenho fornecedor atual, mas quero avaliar prazo de entrega.", "Não gostei desse preço, pode negociar?", "Quero encerrar a cotação deste item e ver opções diferentes.", "Não desejo promoções futuras, embora precise de um orçamento hoje.", "Talvez eu peça se houver estoque imediato.", "Não tenho demanda agora, mas guarde a tabela para mim."],
    }
    alternatives = {
        "MISTA": [("INTERESSADO",), ("INTERESSADO", "INDEFINIDO"), ("NAO_CONTATAR",), ("INTERESSADO",), ("INTERESSADO",), ("INTERESSADO",), ("INTERESSADO",), ("NAO_CONTATAR",), ("INTERESSADO", "INDEFINIDO"), ("INTERESSADO", "INDEFINIDO")],
    }
    result: list[Case] = []
    number = 0
    for category, messages in groups.items():
        for offset, message in enumerate(messages):
            number += 1
            result.append(Case(f"e1012r2-{number:03d}", category, message, alternatives.get(category, [(category,)])[offset] if category == "MISTA" else (category,)))
    assert len(result) == 100
    return result


async def main() -> None:
    classifier = OllamaClassifier()
    context = "Campanha: presente\nMensagem promocional: oferta fictícia de catálogo."
    rows = []
    for case in cases():
        started = time.perf_counter()
        result = await classifier.classify(case.message, context)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        origin = "deterministic" if result.raw_response.startswith("deterministic:") else "fallback" if result.raw_response.startswith(("ollama:", "guard:")) else "qwen3"
        rows.append({**asdict(case), "actual": result.category.value, "raw": result.raw_response, "needs_human_review": result.needs_human_review, "origin": origin, "latency_ms": elapsed})
    times = [row["latency_ms"] for row in rows]
    metrics = {
        "total": len(rows), "correct": sum(row["actual"] in row["acceptable"] for row in rows),
        "by_category": {category: {"total": len(subset), "correct": sum(row["actual"] in row["acceptable"] for row in subset), "review": sum(row["needs_human_review"] for row in subset)} for category in sorted({row["category"] for row in rows}) if (subset := [row for row in rows if row["category"] == category])},
        "origin_counts": dict(Counter(row["origin"] for row in rows)), "invalid_or_review": sum(row["needs_human_review"] for row in rows),
        "false_refusal": sum(row["actual"] == "SEM_INTERESSE" and "SEM_INTERESSE" not in row["acceptable"] for row in rows), "false_interest": sum(row["actual"] == "INTERESSADO" and "INTERESSADO" not in row["acceptable"] for row in rows),
        "mean_ms": round(statistics.mean(times), 2), "median_ms": round(statistics.median(times), 2), "p95_ms": sorted(times)[94],
    }
    output = Path("docs/e10_1_2_round2_matrix.json")
    report = {"matrix_hash": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "classifier_hash": hashlib.sha256(Path("backend/app/integrations/ai/ollama.py").read_bytes()).hexdigest(), "metrics": metrics, "cases": rows}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"matrix_hash": report["matrix_hash"], "classifier_hash": report["classifier_hash"], "metrics": metrics, "output": str(output)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
