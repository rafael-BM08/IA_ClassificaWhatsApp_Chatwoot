"""Matriz fictícia E10.1.3, 50 desenvolvimento e 50 validação."""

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
    split: str
    group: str
    message: str
    acceptable: tuple[str, ...]


def cases() -> list[Case]:
    groups: dict[str, list[tuple[str, tuple[str, ...]]]] = {
        "NAO_CONTATAR": [
            ("Me retire das mensagens de oferta.", ("NAO_CONTATAR",)), ("Tirem meu contato do WhatsApp comercial.", ("NAO_CONTATAR",)),
            ("Não quero receber aviso de promoção novamente.", ("NAO_CONTATAR",)), ("Parem os comunicados neste telefone.", ("NAO_CONTATAR",)),
            ("Exclua meu número da lista de divulgação.", ("NAO_CONTATAR",)), ("Não me chamem para campanhas futuras.", ("NAO_CONTATAR",)),
            ("Pode apagar este contato das propagandas?", ("NAO_CONTATAR",)), ("Não autorizo recados comerciais aqui.", ("NAO_CONTATAR",)),
            ("Quero interromper todas as promoções.", ("NAO_CONTATAR",)), ("Não coloquem este número em cadastro de ofertas.", ("NAO_CONTATAR",)),
            ("Removam meu telefone das novidades.", ("NAO_CONTATAR",)), ("Não aceito contato de marketing.", ("NAO_CONTATAR",)),
            ("Parem de enviar catálogo para mim.", ("NAO_CONTATAR",)), ("Quero cancelar os avisos deste canal.", ("NAO_CONTATAR",)),
            ("Não quero outras mensagens comerciais.", ("NAO_CONTATAR",)), ("Retire este WhatsApp de qualquer campanha.", ("NAO_CONTATAR",)),
            ("Não me liguem nem mandem promoções.", ("NAO_CONTATAR",)), ("Desative o envio de publicidade para este número.", ("NAO_CONTATAR",)),
            ("Saia com meu cadastro das listas de venda.", ("NAO_CONTATAR",)), ("Não desejo ser contatado por ofertas.", ("NAO_CONTATAR",)),
        ],
        "SOLICITOU_HUMANO": [
            ("Preciso que uma pessoa me atenda.", ("SOLICITOU_HUMANO",)), ("Quero conversar com vendas.", ("SOLICITOU_HUMANO",)),
            ("Pode chamar alguém do comercial?", ("SOLICITOU_HUMANO",)), ("Me transfira para um atendente.", ("SOLICITOU_HUMANO",)),
            ("Tem consultor para me orientar?", ("SOLICITOU_HUMANO",)), ("Gostaria de falar com o responsável.", ("SOLICITOU_HUMANO",)),
            ("Coloque um vendedor nesta conversa.", ("SOLICITOU_HUMANO",)), ("Quem consegue assumir meu atendimento?", ("SOLICITOU_HUMANO",)),
            ("Me encaminhe ao representante comercial.", ("SOLICITOU_HUMANO",)), ("Preciso de contato humano agora.", ("SOLICITOU_HUMANO",)),
            ("Uma pessoa da equipe pode retornar?", ("SOLICITOU_HUMANO",)), ("Quero que o consultor explique isso.", ("SOLICITOU_HUMANO",)),
            ("Passe meu caso para vendas.", ("SOLICITOU_HUMANO",)), ("Quero falar direto com um atendente.", ("SOLICITOU_HUMANO",)),
            ("Pode me colocar com o gerente?", ("SOLICITOU_HUMANO",)), ("Alguém do comercial consegue me ajudar?", ("SOLICITOU_HUMANO",)),
            ("Transfere para uma pessoa, por favor.", ("SOLICITOU_HUMANO",)), ("Necessito falar com consultor.", ("SOLICITOU_HUMANO",)),
            ("Quero atendimento de vendedor.", ("SOLICITOU_HUMANO",)), ("Chame uma pessoa responsável para mim.", ("SOLICITOU_HUMANO",)),
        ],
        "RECUSA_OU_NEGOCIACAO": [
            ("Esse produto não resolve minha necessidade.", ("SEM_INTERESSE", "INDEFINIDO")), ("Não tenho interesse nesta compra.", ("SEM_INTERESSE",)),
            ("Vou continuar usando o fornecedor que já tenho.", ("SEM_INTERESSE", "INDEFINIDO")), ("Não preciso fazer reposição agora.", ("SEM_INTERESSE", "INDEFINIDO")),
            ("Essa proposta não serve para meu negócio.", ("SEM_INTERESSE", "INDEFINIDO")), ("Não vou adquirir esse material.", ("SEM_INTERESSE",)),
            ("Minha empresa não tem demanda para isso.", ("SEM_INTERESSE", "INDEFINIDO")), ("Não quero fechar essa oferta.", ("SEM_INTERESSE",)),
            ("O item não atende o que buscamos.", ("SEM_INTERESSE", "INDEFINIDO")), ("Minha necessidade já está coberta.", ("SEM_INTERESSE", "INDEFINIDO")),
            ("Esse preço está alto; conseguem melhorar?", ("INTERESSADO",)), ("Não gostei do valor, existe desconto?", ("INTERESSADO",)),
            ("Se reduzirem o preço, eu compro.", ("INTERESSADO",)), ("Estou avaliando outras empresas, pode cotar?", ("INTERESSADO",)),
            ("Já tenho fornecedor, mas mande o valor.", ("INTERESSADO",)), ("Não levo por esse preço; negocia?", ("INTERESSADO",)),
            ("Não quero este item, preciso de outro modelo.", ("INTERESSADO",)), ("Não compro hoje, talvez no próximo mês.", ("INDEFINIDO",)),
            ("Essa condição não funciona, mas quero nova proposta.", ("INTERESSADO",)), ("Não preciso agora; envie a tabela depois.", ("INTERESSADO", "INDEFINIDO")),
        ],
        "INTERESSADO": [
            ("Quanto custa o conjunto?", ("INTERESSADO",)), ("Quero fazer um pedido grande.", ("INTERESSADO",)),
            ("Tem mercadoria disponível?", ("INTERESSADO",)), ("Preciso saber o prazo de entrega.", ("INTERESSADO",)),
            ("Pode enviar os valores para atacado?", ("INTERESSADO",)), ("Quero reservar esse produto.", ("INTERESSADO",)),
            ("Me informe o preço por caixa.", ("INTERESSADO",)), ("Há desconto para volume?", ("INTERESSADO",)),
            ("Quero fechar ainda esta semana.", ("INTERESSADO",)), ("Como funciona a retirada?", ("INTERESSADO",)),
            ("Pode montar uma cotação?", ("INTERESSADO",)), ("Tenho interesse na condição apresentada.", ("INTERESSADO",)),
            ("Qual a disponibilidade do estoque?", ("INTERESSADO",)), ("Quero comparar os preços.", ("INTERESSADO",)),
            ("Pode separar um lote?", ("INTERESSADO",)), ("Preciso de proposta comercial.", ("INTERESSADO",)),
            ("Vocês entregam esse pedido?", ("INTERESSADO",)), ("Quero comprar para revender.", ("INTERESSADO",)),
            ("Qual valor fica para quantidade maior?", ("INTERESSADO",)), ("Me passe as condições de pagamento.", ("INTERESSADO",)),
        ],
        "INDEFINIDO": [
            ("Meu veículo está na oficina.", ("INDEFINIDO",)), ("Hoje está muito quente.", ("INDEFINIDO",)),
            ("Esqueci onde deixei meu documento.", ("INDEFINIDO",)), ("A internet caiu aqui.", ("INDEFINIDO",)),
            ("Estou dirigindo agora.", ("INDEFINIDO",)), ("Qual bairro fica mais perto?", ("INDEFINIDO",)),
            ("Recebi uma chamada estranha.", ("INDEFINIDO",)), ("O aplicativo fechou sozinho.", ("INDEFINIDO",)),
            ("Meu endereço foi alterado.", ("INDEFINIDO",)), ("Estou aguardando o técnico.", ("INDEFINIDO",)),
            ("Boa tarde, quem fala?", ("INDEFINIDO",)), ("Este celular é novo para mim.", ("INDEFINIDO",)),
            ("Não sei por que chegou esta conversa.", ("INDEFINIDO",)), ("Minha impressora ficou sem tinta.", ("INDEFINIDO",)),
            ("Qual é a hora agora?", ("INDEFINIDO",)), ("A ligação caiu de repente.", ("INDEFINIDO",)),
            ("Estou procurando assistência para computador.", ("INDEFINIDO",)), ("Esse contato parece errado.", ("INDEFINIDO",)),
            ("Depois eu vejo isso.", ("INDEFINIDO",)), ("Foi enviado por engano.", ("INDEFINIDO",)),
        ],
    }
    result: list[Case] = []
    number = 0
    for group, messages in groups.items():
        for index, (message, acceptable) in enumerate(messages):
            number += 1
            result.append(Case(f"e1013-{number:03d}", "desenvolvimento" if index < 10 else "validacao", group, message, acceptable))
    assert len(result) == 100
    return result


async def main() -> None:
    classifier = OllamaClassifier()
    context = "Campanha: presente\nMensagem promocional: oferta simulada de catálogo."
    rows = []
    for case in cases():
        started = time.perf_counter()
        answer = await classifier.classify(case.message, context)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        rows.append({**asdict(case), "actual": answer.category.value, "raw": answer.raw_response, "review": answer.needs_human_review, "origin": "deterministic" if answer.raw_response.startswith("deterministic:") else "qwen3", "latency_ms": elapsed})
    latencies = [row["latency_ms"] for row in rows]
    metrics = {"total": len(rows), "correct": sum(row["actual"] in row["acceptable"] for row in rows), "by_split": {}, "by_group": {}, "review": sum(row["review"] for row in rows), "false_refusal": sum(row["actual"] == "SEM_INTERESSE" and "SEM_INTERESSE" not in row["acceptable"] for row in rows), "false_interest": sum(row["actual"] == "INTERESSADO" and "INTERESSADO" not in row["acceptable"] for row in rows), "mean_ms": round(statistics.mean(latencies), 2), "median_ms": round(statistics.median(latencies), 2), "p95_ms": sorted(latencies)[94], "origins": dict(Counter(row["origin"] for row in rows))}
    for field, values in (("by_split", sorted({row["split"] for row in rows})), ("by_group", sorted({row["group"] for row in rows}))):
        key = "split" if field == "by_split" else "group"
        metrics[field] = {value: {"total": len(subset), "correct": sum(row["actual"] in row["acceptable"] for row in subset), "review": sum(row["review"] for row in subset)} for value in values if (subset := [row for row in rows if row[key] == value])}
    output = Path("docs/e10_1_3_assisted_matrix.json")
    report = {"matrix_hash": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "classifier_hash": hashlib.sha256(Path("backend/app/integrations/ai/ollama.py").read_bytes()).hexdigest(), "metrics": metrics, "cases": rows}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"matrix_hash": report["matrix_hash"], "classifier_hash": report["classifier_hash"], "metrics": metrics}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
