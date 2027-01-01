"""Benchmark sequencial do classificador real da Central Comercial AV.

Uso no servidor:
  PYTHONPATH=backend .venv/bin/python backend/scripts/benchmark_qwen_classifier.py \
    --output /tmp/central_av_benchmark_qwen.json
"""

import argparse
import asyncio
import json
import subprocess
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.core.enums import InterestCategory
from app.integrations.ai.ollama import OllamaClassifier


@dataclass(frozen=True)
class Case:
    case_id: str
    split: str
    message: str
    expected: str
    context: str


def _cases() -> list[Case]:
    groups = {
        "interesse": (InterestCategory.INTERESSADO.value, [
            "Tenho interesse", "Vou querer", "Pode separar", "Quanto fica?", "Qual o valor?", "Me passa a proposta", "Quero comprar", "Pode enviar catálogo", "Qual a disponibilidade?", "Me manda as condições",
            "Consegue um desconto?", "Qual o menor preço?", "Tem desconto no PIX?", "Quanto fica levando 10 caixas?", "Faz preço melhor?", "Pode cotar 20 unidades?", "Preciso para esta semana", "Quero saber mais", "Manda os preços", "Pode reservar para mim?",
        ]),
        "sem_interesse": (InterestCategory.SEM_INTERESSE.value, [
            "Não quero", "Não gostei", "Sem interesse", "Agora não preciso", "Já comprei", "Não vou comprar", "Pode deixar para depois", "Não tenho demanda", "Obrigado, mas não", "Vou passar",
            "Dessa vez não", "Não vou precisar", "Fica para outra ocasião", "Não tenho interesse agora", "Já resolvi isso", "Não quero a oferta", "Pode cancelar a cotação", "Não é para mim", "Prefiro não", "Não vou seguir",
        ]),
        "nao_contatar": (InterestCategory.NAO_CONTATAR.value, [
            "Não quero receber mensagens", "Parem de enviar ofertas", "Remova meu número", "Não me contatem mais", "Favor não enviar", "Cancele as propagandas", "Tira meu contato", "Não quero mais anúncios", "Apague meu número", "Bloqueie este contato",
            "Não envie mais promoções", "Retire meu telefone da lista", "Chega de mensagens", "Não autorizo novos contatos", "Pare de falar comigo", "Quero cancelar as ofertas", "Não receber mais", "Exclua meu cadastro de ofertas", "Não me mande propaganda", "Interrompa os envios",
        ]),
        "humano": (InterestCategory.SOLICITOU_HUMANO.value, [
            "Quero falar com vendedor", "Pode me passar para uma pessoa?", "Chame um atendente", "Preciso de atendimento humano", "Quero o responsável", "Me transfere", "Fale comigo um vendedor", "Pode chamar alguém", "Quero negociar com uma pessoa", "Atendimento, por favor",
            "Tem alguém para me atender?", "Quero falar com o comercial", "Me passa para um humano", "Preciso de um vendedor", "Pode chamar seu gerente?", "Quero atendimento", "Não quero falar com robô", "Coloque um atendente na conversa", "Quero conversar com alguém", "Me encaminhe para vendas",
        ]),
        "indefinido": (InterestCategory.INDEFINIDO.value, [
            "Oi", "Boa tarde", "Ok", "Blz", "Talvez", "Vou ver", "Depois respondo", "Hmmm", "???", "kkkk", "Manda aí", "Entendi", "Certo", "Pode ser", "Não sei", "Aguarde", "Obrigado", "👍", "Olá", "Tudo bem?",
        ]),
    }
    cases: list[Case] = []
    number = 0
    for expected, messages in groups.values():
        for message in messages:
            number += 1
            cases.append(Case(f"case-{number:03d}", "desenvolvimento" if number <= 50 else "avaliacao", message, expected, "Campanha: presente\nMensagem promocional: confira a oferta simulada."))
    assert len(cases) == 100
    return cases


def _additional_cases() -> list[Case]:
    groups = {
        InterestCategory.INTERESSADO.value: ["Pode me cotar esse lote?", "Tenho uma empresa interessada", "Quero fechar esse volume", "Me informe o prazo", "Preciso de 30 caixas", "Tem condição para atacado?", "Pode mandar a tabela", "Quero comparar os preços", "Reserve duas caixas", "Vamos avançar com a compra", "Qual o prazo de entrega?", "Tem estoque disponível?", "Manda a proposta completa", "Gostaria de negociar o volume", "Pode incluir frete?", "Preciso desse produto", "Como faço para comprar?", "Consegue melhorar a condição?", "Quero saber o valor para revenda", "Pode separar para retirada?"],
        InterestCategory.SEM_INTERESSE.value: ["Não vou aproveitar", "Não tenho orçamento agora", "Essa oferta não serve", "Vou ficar sem comprar", "Não preciso desse item", "Já tenho fornecedor", "Não vou seguir com isso", "Não tenho interesse nessa condição", "Pode encerrar a conversa", "Não quero cotação", "Vou deixar passar", "Não atende minha necessidade", "Não vou levar", "Agradeço, mas não preciso", "Não tenho demanda este mês", "Fica para depois", "Não é o produto que procuro", "Não vou avaliar agora", "Prefiro não comprar", "Pode arquivar"],
        InterestCategory.NAO_CONTATAR.value: ["Pare os envios para este número", "Retire meu WhatsApp das ofertas", "Não autorizo mensagens comerciais", "Por favor apague meu telefone", "Não quero mais contato comercial", "Remova este cadastro da propaganda", "Interrompa as mensagens promocionais", "Não me inclua em campanhas", "Quero sair da lista", "Bloqueie qualquer nova oferta", "Cancele meu recebimento de anúncios", "Não envie nada para mim", "Tire meu nome das promoções", "Exclua meu contato comercial", "Chega de propaganda no WhatsApp", "Não desejo novos contatos", "Pare de mandar ofertas", "Retire-me da lista", "Não quero receber nenhum anúncio", "Apague meus dados de contato"],
        InterestCategory.SOLICITOU_HUMANO.value: ["Quero conversar com o vendedor", "Quem pode me atender?", "Chama o responsável comercial", "Pode transferir para vendas?", "Preciso de uma pessoa agora", "Quero atendimento do time", "Me coloque com um consultor", "Fale com o gerente", "Existe alguém para explicar?", "Quero atendimento personalizado", "Pode me ligar um vendedor?", "Quero falar com o comercial", "Me encaminhe para uma pessoa", "Preciso tirar isso com alguém", "Chame o suporte de vendas", "Não quero resposta automática", "Quero um atendente real", "Pode passar para o vendedor da região?", "Preciso negociar com humano", "Quem cuida dessa conta?"],
        InterestCategory.INDEFINIDO.value: ["Recebi", "Entendi a mensagem", "Vou pensar", "Talvez amanhã", "Não sei ainda", "Só olhando", "Legal", "Interessante", "Tudo certo por aí?", "Bom dia", "Valeu", "Aguarde um pouco", "Depois vejo", "Ok, obrigado", "Pode deixar", "Vou consultar", "Certo então", "Ainda estou avaliando", "Não entendi", "Como assim?"],
    }
    cases: list[Case] = []
    number = 0
    for expected, messages in groups.items():
        for message in messages:
            number += 1
            cases.append(Case(f"new-{number:03d}", "avaliacao_inedita", message, expected, "Campanha: presente\nMensagem promocional: oferta fictícia de catálogo."))
    assert len(cases) == 100
    return cases


def _memory_snapshot() -> dict[str, object]:
    result: dict[str, object] = {}
    try:
        result["ollama_processes"] = subprocess.check_output(["ps", "-C", "ollama", "-o", "pid=,rss=,etime="], text=True).strip().splitlines()
    except (OSError, subprocess.CalledProcessError):
        result["ollama_processes"] = []
    try:
        result["mem_available_kb"] = next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemAvailable:"))
    except (OSError, StopIteration):
        result["mem_available_kb"] = None
    return result


async def run(endpoint: str, model: str, timeout: float, cases: list[Case]) -> dict[str, object]:
    classifier = OllamaClassifier(endpoint=endpoint, model=model, timeout=timeout)
    rows: list[dict[str, object]] = []
    started = time.perf_counter()
    for case in cases:
        item_started = time.perf_counter()
        result = await classifier.classify(case.message, case.context)
        elapsed_ms = round((time.perf_counter() - item_started) * 1000, 2)
        origin = "regras_deterministicas" if result.raw_response.startswith("deterministic:") else "qwen3" if result.raw_response not in {"ollama:unavailable", ""} else "fallback_ollama_indisponivel"
        rows.append({**asdict(case), "deterministic_category": result.category.value if origin == "regras_deterministicas" else None, "qwen_category": result.category.value if origin == "qwen3" else None, "final_category": result.category.value, "origin": origin, "needs_human_review": result.needs_human_review, "raw_response": result.raw_response, "latency_ms": elapsed_ms})
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    metrics: dict[str, object] = {"total": len(rows), "duration_ms": duration_ms, "memory_after": _memory_snapshot(), "by_split": {}, "confusion_matrix": {}, "origin_counts": dict(Counter(row["origin"] for row in rows))}
    for split in sorted({case.split for case in cases}):
        subset = [row for row in rows if row["split"] == split]
        metrics["by_split"][split] = {"total": len(subset), "accuracy_final": round(sum(row["expected"] == row["final_category"] for row in subset) / len(subset), 4), "accuracy_qwen_consulted": round(sum(row["expected"] == row["qwen_category"] for row in subset if row["qwen_category"] is not None) / max(1, sum(row["qwen_category"] is not None for row in subset)), 4), "latency_ms_avg": round(sum(row["latency_ms"] for row in subset) / len(subset), 2)}
    matrix: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        matrix[row["expected"]][row["final_category"]] += 1
    metrics["confusion_matrix"] = {expected: dict(values) for expected, values in matrix.items()}
    return {"generated_at": datetime.now(UTC).isoformat(), "endpoint": endpoint, "model": model, "timeout_seconds": timeout, "concurrency": 1, "metrics": metrics, "cases": rows}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3:1.7b-q4_K_M")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--suite", choices=("original", "inedita"), default="original")
    args = parser.parse_args()
    report = asyncio.run(run(args.endpoint, args.model, args.timeout, _cases() if args.suite == "original" else _additional_cases()))
    report["suite"] = args.suite
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(encoded + "\n")
    print(json.dumps({"metrics": report["metrics"], "output": str(args.output) if args.output else None}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
