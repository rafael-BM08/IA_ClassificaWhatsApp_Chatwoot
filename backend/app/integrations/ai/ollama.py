from dataclasses import dataclass

import httpx

from ...core.enums import InterestCategory


@dataclass(frozen=True)
class Classification:
    category: InterestCategory
    raw_response: str
    needs_human_review: bool


class OllamaClassifier:
    def __init__(self, endpoint: str = "http://127.0.0.1:11434", model: str = "qwen3:1.7b-q4_K_M", timeout: float = 20.0) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.model = model
        self.timeout = timeout

    async def classify(self, message: str) -> Classification:
        lowered = message.casefold()
        if any(term in lowered for term in ("não quero essa oferta", "nao quero essa oferta", "não enviar", "nao enviar", "remover", "não contatar", "nao contatar", "não me contatem", "nao me contatem", "não receber", "nao receber", "parem", "tira meu número", "tira meu numero")):
            return Classification(InterestCategory.NAO_CONTATAR, "deterministic:no_contact", False)
        if any(term in lowered for term in ("atendente", "humano", "vendedor", "pessoa")):
            return Classification(InterestCategory.SOLICITOU_HUMANO, "deterministic:human", False)
        if any(term in lowered for term in ("não tenho interesse", "nao tenho interesse", "sem interesse", "agora não preciso", "agora nao preciso", "já comprei", "ja comprei", "não vou comprar", "nao vou comprar")):
            return Classification(InterestCategory.SEM_INTERESSE, "deterministic:no_interest", False)
        if any(term in lowered for term in ("tenho interesse", "quero comprar", "pode me enviar preço", "pode me enviar preco", "me manda a proposta", "tem disponibilidade", "gostaria de cotar", "como faço o pedido", "como faco o pedido", "pode separar", "quero saber mais", "qual o valor", "quero 10 unidades", "tem desconto", "cotação urgente", "cotacao urgente")):
            return Classification(InterestCategory.INTERESSADO, "deterministic:interest", False)
        prompt = (
            "Classifique a mensagem em uma categoria: INTERESSADO, SEM_INTERESSE, "
            "SOLICITOU_HUMANO, NAO_CONTATAR ou INDEFINIDO. Responda apenas com a categoria.\n"
            f"Mensagem: {message}"
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(f"{self.endpoint}/api/generate", json={"model": self.model, "prompt": prompt, "stream": False, "think": False, "options": {"temperature": 0, "num_ctx": 2048}})
                response.raise_for_status()
                raw = str(response.json().get("response", "")).strip().upper()
        except (httpx.HTTPError, ValueError):
            return Classification(InterestCategory.INDEFINIDO, "ollama:unavailable", True)
        try:
            category = InterestCategory(raw)
        except ValueError:
            return Classification(InterestCategory.INDEFINIDO, raw, True)
        return Classification(category, raw, category == InterestCategory.INDEFINIDO)

