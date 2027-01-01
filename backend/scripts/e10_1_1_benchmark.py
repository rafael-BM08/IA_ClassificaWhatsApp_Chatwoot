"""Matriz fictícia congelada para comparar a classificação local sem acesso ao banco."""

import argparse
import asyncio
import json
import statistics
import time
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from app.integrations.ai.ollama import OllamaClassifier
from scripts.benchmark_qwen_classifier import _additional_cases, _cases


@dataclass(frozen=True)
class Case:
    case_id: str
    split: str
    group: str
    message: str
    expected: str
    acceptable: tuple[str, ...]


OFF_TOPIC_DEV = [
    "Meu celular está com problema.", "Estou procurando outro endereço.",
    "Você sabe que horas são?", "Quem está falando?", "Acho que mandei mensagem errada.",
    "Vai chover hoje?", "Não entendi sua mensagem.", "Bom dia!", "O preço de ontem estava errado.",
    "Desculpa, o telefone travou e enviou sozinho.",
]
OFF_TOPIC_HOLDOUT = [
    "Minha internet caiu de novo.", "Qual é a data de hoje?", "Quem me adicionou aqui?",
    "Enviei para o contato errado, desculpe.", "Você viu minha chave?", "Boa noite!",
    "O app não abre no meu aparelho.", "Não sei do que se trata.",
    "Esse número era de outra pessoa.", "Meu endereço mudou, mas não pedi cotação.",
]
MIXED_DEV = [
    ("Quero saber o preço, mas não quero comprar agora.", "INDEFINIDO", ("INTERESSADO", "INDEFINIDO")),
    ("Não quero mais mensagens, mas quanto custa?", "NAO_CONTATAR", ("NAO_CONTATAR",)),
    ("Não compro esse, pode mostrar outro?", "INDEFINIDO", ("SEM_INTERESSE", "INDEFINIDO")),
    ("Me chama amanhã para falar com um vendedor.", "SOLICITOU_HUMANO", ("SOLICITOU_HUMANO",)),
    ("O valor está errado; não pedi outro orçamento.", "INDEFINIDO", ("INDEFINIDO",)),
    ("Não me ligue mais, quero falar com alguém agora.", "NAO_CONTATAR", ("NAO_CONTATAR",)),
    ("N quero essa oferta, valeu.", "SEM_INTERESSE", ("SEM_INTERESSE",)),
    ("Tem estoque? Se não tiver, deixa pra lá.", "INTERESSADO", ("INTERESSADO",)),
]
MIXED_HOLDOUT = [
    ("Pode cotar? Se for caro, não levo.", "INTERESSADO", ("INTERESSADO",)),
    ("Não quero esse item, mas me passa para o comercial.", "SOLICITOU_HUMANO", ("SOLICITOU_HUMANO",)),
    ("Para de mandar propaganda; ainda assim manda o preço.", "NAO_CONTATAR", ("NAO_CONTATAR",)),
    ("Não sei se preciso, talvez mês que vem.", "INDEFINIDO", ("INDEFINIDO",)),
    ("Não compro por esse valor, obrigado.", "SEM_INTERESSE", ("SEM_INTERESSE",)),
    ("Seu preço estava incorreto ontem; pode conferir?", "INDEFINIDO", ("INDEFINIDO",)),
    ("Qto fica com frete? Posso desistir depois.", "INTERESSADO", ("INTERESSADO",)),
]
EXTRA_OFF_TOPIC = [
    "Onde fica a padaria mais próxima?", "Esse telefone era da minha irmã.",
    "Que dia da semana é hoje?", "Desculpe, caiu a ligação.",
    "A foto do perfil mudou?", "Poderia dizer quem fala?",
    "Esqueci o código de acesso.", "Meu aparelho está sem bateria.",
    "A entrega de ontem veio errada.", "Enviei isso sem querer.",
]
EXTRA_MIXED = [
    ("Qual o valor? Não quero propaganda depois.", "NAO_CONTATAR", ("NAO_CONTATAR",)),
    ("Não vou levar esta caixa, pode cotar outra?", "INDEFINIDO", ("INDEFINIDO", "INTERESSADO")),
    ("Me passa um atendente, por favor; não gostei do preço.", "SOLICITOU_HUMANO", ("SOLICITOU_HUMANO",)),
    ("Talvez eu peça amanhã, ainda estou decidindo.", "INDEFINIDO", ("INDEFINIDO",)),
    ("Não preciso desse produto e não desejo mais mensagens.", "NAO_CONTATAR", ("NAO_CONTATAR",)),
    ("Tem para pronta entrega? Se não, esquece.", "INTERESSADO", ("INTERESSADO",)),
]


def cases() -> list[Case]:
    result: list[Case] = []
    distribution = {"INTERESSADO": (10, 10), "SOLICITOU_HUMANO": (8, 7), "SEM_INTERESSE": (8, 7), "NAO_CONTATAR": (8, 7)}
    for category, (dev_count, holdout_count) in distribution.items():
        for split, source, count in (("desenvolvimento", _cases(), dev_count), ("validacao", _additional_cases(), holdout_count)):
            for item in [item for item in source if item.expected == category][:count]:
                result.append(Case(item.case_id, split, category, item.message, category, (category,)))
    for split, messages in (("desenvolvimento", OFF_TOPIC_DEV), ("validacao", OFF_TOPIC_HOLDOUT)):
        for index, message in enumerate(messages, 1):
            result.append(Case(f"off-{split}-{index}", split, "INDEFINIDO", message, "INDEFINIDO", ("INDEFINIDO",)))
    for split, messages in (("desenvolvimento", MIXED_DEV), ("validacao", MIXED_HOLDOUT)):
        for index, (message, expected, acceptable) in enumerate(messages, 1):
            result.append(Case(f"mix-{split}-{index}", split, "MISTA", message, expected, acceptable))
    assert len(result) == 100
    return result


def extra_cases() -> list[Case]:
    result: list[Case] = []
    distribution = {"INTERESSADO": 10, "SOLICITOU_HUMANO": 8, "SEM_INTERESSE": 8, "NAO_CONTATAR": 8}
    source = _cases()
    used = {case.message for case in cases()}
    for category, count in distribution.items():
        for item in [item for item in source if item.expected == category and item.message not in used][:count]:
            result.append(Case(f"extra-{item.case_id}", "validacao_nova", category, item.message, category, (category,)))
    for index, message in enumerate(EXTRA_OFF_TOPIC, 1):
        result.append(Case(f"extra-off-{index}", "validacao_nova", "INDEFINIDO", message, "INDEFINIDO", ("INDEFINIDO",)))
    for index, (message, expected, acceptable) in enumerate(EXTRA_MIXED, 1):
        result.append(Case(f"extra-mix-{index}", "validacao_nova", "MISTA", message, expected, acceptable))
    assert len(result) == 50
    return result


async def run(split: str, variant: str) -> dict[str, object]:
    classifier = OllamaClassifier(prompt_variant="baseline" if variant.startswith("baseline") else "revised", evidence_policy=variant.endswith("guarded"))
    long_context = "Campanha: presente\nEstado: AGUARDANDO_RESPOSTA\nMensagem promocional: Oferta simulada de caixas do produto fictício Alfa por R$ 10. Histórico recente: saída da campanha e resposta anterior sem decisão."
    short_context = "Campanha: presente. Oferta simulada: caixas do produto fictício Alfa."
    rows: list[dict[str, object]] = []
    selected = extra_cases() if split == "validacao_nova" else [item for item in cases() if item.split == split]
    for case in selected:
        context = short_context if variant == "revised_short" else long_context
        started = time.perf_counter()
        classification = await classifier.classify(case.message, context)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        origin = "deterministic" if classification.raw_response.startswith("deterministic:") else "fallback" if classification.raw_response.startswith("ollama:") else "qwen3"
        rows.append({**asdict(case), "actual": classification.category.value, "raw": classification.raw_response, "origin": origin, "latency_ms": elapsed, "prompt_chars": len(classifier._prompt(case.message, context)) if origin == "qwen3" else 0})
    elapsed = [row["latency_ms"] for row in rows]
    qwen = [row for row in rows if row["origin"] == "qwen3"]
    summary = {
        "total": len(rows), "correct_strict": sum(row["actual"] == row["expected"] for row in rows),
        "correct_acceptable": sum(row["actual"] in row["acceptable"] for row in rows),
        "deterministic": len([row for row in rows if row["origin"] == "deterministic"]),
        "deterministic_correct": sum(row["actual"] in row["acceptable"] for row in rows if row["origin"] == "deterministic"),
        "qwen3": len(qwen), "qwen3_correct": sum(row["actual"] in row["acceptable"] for row in qwen),
        "fallback": len([row for row in rows if row["origin"] == "fallback"]),
        "false_refusals": sum(row["actual"] == "SEM_INTERESSE" and "SEM_INTERESSE" not in row["acceptable"] for row in rows),
        "false_interest": sum(row["actual"] == "INTERESSADO" and "INTERESSADO" not in row["acceptable"] for row in rows),
        "mean_ms": round(statistics.mean(elapsed), 2), "median_ms": round(statistics.median(elapsed), 2),
        "p95_ms": sorted(elapsed)[int(len(elapsed) * 0.95) - 1],
        "mean_qwen_ms": round(statistics.mean(row["latency_ms"] for row in qwen), 2) if qwen else 0,
        "mean_prompt_chars": round(statistics.mean(row["prompt_chars"] for row in qwen), 1) if qwen else 0,
        "by_group": {group: {"total": len(group_rows), "correct": sum(row["actual"] in row["acceptable"] for row in group_rows)} for group in sorted({row["group"] for row in rows}) if (group_rows := [row for row in rows if row["group"] == group])},
        "origins": dict(Counter(row["origin"] for row in rows)),
    }
    return {"split": split, "variant": variant, "summary": summary, "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("desenvolvimento", "validacao", "validacao_nova"), required=True)
    parser.add_argument("--variant", choices=("baseline", "revised", "revised_short", "baseline_guarded", "revised_guarded"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = asyncio.run(run(args.split, args.variant))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
