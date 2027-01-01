"""Orquestra a decisão final de triagem sem duplicar regras HTTP."""

import re
import unicodedata
from dataclasses import dataclass

from ..integrations.ai.ollama import Classification, OllamaClassifier


@dataclass(frozen=True)
class ClassificationDecision:
    classification: Classification
    provisional_promotional_hold: bool


def _is_suspected_opt_out(message: str, classification: Classification) -> bool:
    """Retém somente indícios de descadastramento ainda sem evidência definitiva."""
    if classification.category.value == "NAO_CONTATAR":
        return False
    normalized = "".join(character for character in unicodedata.normalize("NFKD", message.casefold()) if not unicodedata.combining(character))
    if re.search(r"\b(produto|item|oferta|pedido|cotacao|preco|valor)\b", normalized):
        return False
    return bool(re.search(r"\b(nao quero mais|nao me (chamem|procurem|liguem)|pare de (me )?(mandar|enviar)|tir\w*|remov\w*|exclu\w*).{0,70}\b", normalized))


async def decide(message: str, context: str, examples: list[tuple[str, str]], classifier: OllamaClassifier) -> ClassificationDecision:
    """Aplica regras prioritárias, Qwen3, parser e validação no classificador local."""
    classification = await classifier.classify(message, context, examples)
    return ClassificationDecision(classification, _is_suspected_opt_out(message, classification))
