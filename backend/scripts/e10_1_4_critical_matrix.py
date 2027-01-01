"""Matriz E10.1.4 congelada antes da execução, sem escrita em banco."""

import asyncio
import hashlib
import json
import statistics
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from app.integrations.ai.ollama import OllamaClassifier
from app.services.classification import decide


@dataclass(frozen=True)
class Case:
    case_id: str
    split: str
    group: str
    message: str
    expected: str


DATA = {
    "NAO_CONTATAR": [
        "Tire este celular das divulgações futuras.", "Não quero receber novidades da empresa.", "Apaguem meu contato das listas promocionais.", "Suspenda os comunicados para este número.", "Não permito ofertas no meu WhatsApp.", "Pode excluir meu telefone do marketing?", "Parem os avisos de venda para mim.", "Não coloquem meu cadastro em ações comerciais.", "Removam este contato das publicidades.", "Quero sair das notificações de promoção.", "Não aceito chamadas de campanha.", "Desliguem as mensagens comerciais deste telefone.", "Meu número não deve receber catálogo.", "Não enviem novos anúncios para mim.", "Cancelem todas as comunicações de oferta.", "Não quero ser procurado para compras.", "Exclua este WhatsApp dos disparos.", "Não autorizo divulgação neste contato.", "Retirem meus dados das campanhas de venda.", "Quero encerrar os recados publicitários.", "Não me chamem para novas promoções.", "Interrompam as mensagens de catálogo.", "Não quero contato de marketing novamente.", "Bloqueiem ofertas para este número.", "Saio da lista de comunicação comercial.", "Não desejo receber propagandas daqui.", "Removam meu registro das listas de oferta.", "Parem de me ligar com vendas.", "Quero desativar alertas promocionais.", "Não incluam meu telefone nos próximos disparos.",
    ],
    "SOLICITOU_HUMANO": [
        "Preciso falar com uma pessoa da equipe.", "Transfira minha conversa para vendas.", "Quero orientação de um consultor.", "Alguém consegue atender meu caso?", "Me conecte a um representante.", "Pode passar para atendimento humano?", "Gostaria de conversar com comercial.", "Chame um responsável para responder.", "Quem do time pode me ajudar?", "Coloque um atendente na conversa.", "Quero retorno de um vendedor.", "Há uma pessoa disponível para falar?", "Direcione isso para o setor comercial.", "Necessito atendimento de alguém.", "Pode acionar um consultor?", "Me coloque com o gerente de vendas.", "Alguém pode assumir este atendimento?", "Quero tratar disso com uma pessoa.", "Passe meu pedido ao vendedor.", "Conecte-me com o responsável comercial.", "Preciso de resposta humana.", "Uma pessoa pode esclarecer para mim?", "Peço transferência para um atendente.", "Tem representante para conversar agora?", "Quero falar diretamente com vendas.",
    ],
    "NEGOCIACAO_OU_RECUSA": [
        "O valor ficou pesado, existe condição melhor?", "Se der desconto eu fecho a compra.", "Não compro neste preço, mas aceito contraproposta.", "Estou cotando com concorrentes; envie sua tabela.", "O produto atual não serve, têm outra versão?", "Vou adiar a compra, mande valores no mês que vem.", "Minha empresa já resolveu essa demanda.", "Não vamos adquirir esse material.", "Esse item não atende nossa operação.", "Não existe necessidade de reposição agora.", "Não quero seguir com esta mercadoria.", "A proposta não se encaixa no orçamento.", "Tenho fornecedor fixo, porém quero comparar custos.", "Posso levar se melhorarem o prazo.", "Hoje não fecho, mas me envie a cotação.", "Essa condição é ruim; podem rever?", "Não tenho interesse nessa linha de produtos.", "Nossa demanda já foi atendida.", "Não vou avançar com esse pedido.", "Esse produto não é adequado para nós.",
    ],
    "AMBIGUA_OU_NEGATIVA": [
        "Quem é você?", "O vendedor veio aqui ontem.", "Não gostei desse anúncio.", "Pode parar de falar desse item?", "Quero cancelar meu pedido anterior.", "Esse telefone mudou de dono.", "Hoje estou ocupado.", "Talvez depois.", "Meu computador travou.", "Qual é o endereço da loja?", "Não sei do que se trata.", "A ligação caiu.", "Não preciso de atendimento humano.", "Qual o nome do gerente?", "Não quero esse produto.",
    ],
    "INTERESSADO": [
        "Qual o preço para duas caixas?", "Consigo entrega nesta semana?", "Quero reservar um lote.", "Tem estoque disponível para revenda?", "Envie uma proposta para compra.", "Qual desconto conseguem no atacado?", "Preciso cotar quantidade grande.", "Me informe as formas de pagamento.", "Quero fechar essa condição.", "Pode separar mercadoria para mim?",
    ],
}


def cases() -> list[Case]:
    result = []
    number = 0
    for group, messages in DATA.items():
        dev_count = (len(messages) + 1) // 2
        expected = "INDEFINIDO" if group == "AMBIGUA_OU_NEGATIVA" else ("INTERESSADO" if group == "INTERESSADO" else group)
        if group == "NEGOCIACAO_OU_RECUSA":
            for index, message in enumerate(messages):
                number += 1
                expected = "SEM_INTERESSE" if index in {6, 7, 8, 9, 10, 11, 16, 17, 18, 19} else "INTERESSADO"
                result.append(Case(f"e1014-{number:03d}", "desenvolvimento" if index < dev_count else "validacao", group, message, expected))
            continue
        for index, message in enumerate(messages):
            number += 1
            result.append(Case(f"e1014-{number:03d}", "desenvolvimento" if index < dev_count else "validacao", group, message, expected))
    assert len(result) == 100
    return result


async def main() -> None:
    classifier = OllamaClassifier()
    rows = []
    for case in cases():
        started = time.perf_counter()
        decision = await decide(case.message, "Campanha: presente\nOferta simulada de catálogo.", [], classifier)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        result = decision.classification
        protected = result.category.value == "NAO_CONTATAR" or decision.provisional_promotional_hold
        rows.append({**asdict(case), "actual": result.category.value, "raw": result.raw_response, "review": result.needs_human_review, "provisional_hold": decision.provisional_promotional_hold, "protected": protected, "latency_ms": elapsed})
    latencies = [row["latency_ms"] for row in rows]
    metrics = {
        "total": len(rows), "correct": sum(row["actual"] == row["expected"] for row in rows),
        "false_negative_no_contact": sum(row["group"] == "NAO_CONTATAR" and row["actual"] != "NAO_CONTATAR" for row in rows),
        "no_contact_operationally_protected": sum(row["group"] == "NAO_CONTATAR" and row["protected"] and row["review"] or row["group"] == "NAO_CONTATAR" and row["actual"] == "NAO_CONTATAR" for row in rows),
        "critical_without_action_or_review": sum((row["group"] == "NAO_CONTATAR" and not row["protected"]) or (row["group"] == "SOLICITOU_HUMANO" and row["actual"] != "SOLICITOU_HUMANO" and not row["review"]) for row in rows),
        "false_refusal": sum(row["actual"] == "SEM_INTERESSE" and row["expected"] != "SEM_INTERESSE" for row in rows),
        "review": sum(row["review"] for row in rows), "provisional_holds": sum(row["provisional_hold"] for row in rows),
        "mean_ms": round(statistics.mean(latencies), 2), "median_ms": round(statistics.median(latencies), 2), "p95_ms": sorted(latencies)[94], "by_group": {}, "by_split": {},
    }
    for field in ("group", "split"):
        metrics[f"by_{field}"] = {value: {"total": len(subset), "correct": sum(row["actual"] == row["expected"] for row in subset), "review": sum(row["review"] for row in subset), "protected": sum(row["protected"] for row in subset)} for value in sorted({row[field] for row in rows}) if (subset := [row for row in rows if row[field] == value])}
    report = {"matrix_hash": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "classifier_hash": hashlib.sha256(Path("backend/app/integrations/ai/ollama.py").read_bytes()).hexdigest(), "metrics": metrics, "cases": rows}
    Path("docs/e10_1_4_critical_matrix.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"matrix_hash": report["matrix_hash"], "classifier_hash": report["classifier_hash"], "metrics": metrics}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
