"""Exemplos revisados do conjunto local para consulta contextual do classificador."""

import csv
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

_DATASET = Path(__file__).resolve().parents[2] / "data" / "classificacao_dificil_treino.csv"
_STOP_WORDS = frozenset(
    ["a", "ao", "aos", "as", "com", "da", "das", "de", "do", "dos", "e", "em", "o", "os", "para", "por", "que", "um", "uma", "no", "na"]
)


def _tokens(value: str) -> set[str]:
    folded = "".join(
        char
        for char in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(char)
    )
    return {
        token
        for token in re.findall(r"[a-z]+", folded)
        if len(token) > 1 and token not in _STOP_WORDS
    }


@lru_cache(maxsize=1)
def _load_examples() -> tuple[tuple[str, str, str], ...]:
    if not _DATASET.exists():
        return ()
    with _DATASET.open(encoding="utf-8-sig", newline="") as dataset:
        return tuple(
            (row["contexto_campanha"], row["resposta_cliente"], row["classificacao"])
            for row in csv.DictReader(dataset, delimiter=";")
            if row.get("contexto_campanha")
            and row.get("resposta_cliente")
            and row.get("classificacao")
        )


def curated_examples(
    message: str, context: str | None, *, limit: int = 2
) -> list[tuple[str, str]]:
    """Retorna poucos exemplos semelhantes; a planilha de avaliação nunca é consultada."""
    if limit <= 0:
        return []

    message_tokens = _tokens(message)
    context_tokens = _tokens(context or "")
    ranked: list[tuple[float, str, str]] = []
    for campaign, reply, category in _load_examples():
        reply_tokens = _tokens(reply)
        campaign_tokens = _tokens(campaign)
        overlap = message_tokens & reply_tokens
        # A resposta do cliente é o sinal principal. Contexto de campanha só
        # desempata casos próximos, evitando que "oferta" conecte tudo.
        score = 3.0 * len(overlap) / max(1, len(message_tokens | reply_tokens))
        score += 0.5 * len(context_tokens & campaign_tokens) / max(
            1, len(context_tokens | campaign_tokens)
        )
        if overlap and score >= 0.12:
            sample = f"contexto: {campaign}; resposta: {reply}"
            ranked.append((score, sample, category))

    ranked.sort(key=lambda item: item[0], reverse=True)
    return [(sample, category) for _, sample, category in ranked[:limit]]
