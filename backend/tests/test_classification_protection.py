import asyncio

from app.core.enums import InterestCategory
from app.integrations.ai.ollama import Classification
from app.services.classification import decide


class StubClassifier:
    def __init__(self, category: InterestCategory):
        self.category = category

    async def classify(self, *_args):
        return Classification(self.category, "stub", self.category == InterestCategory.INDEFINIDO)


def test_suspected_opt_out_is_retained_without_definitive_block():
    decision = asyncio.run(decide("Não quero mais nada de vocês", "Campanha: presente", [], StubClassifier(InterestCategory.INDEFINIDO)))
    assert decision.classification.category == InterestCategory.INDEFINIDO
    assert decision.provisional_promotional_hold is True


def test_product_refusal_is_not_retained_as_contact_opt_out():
    decision = asyncio.run(decide("Não quero mais esse produto", "Campanha: presente", [], StubClassifier(InterestCategory.SEM_INTERESSE)))
    assert decision.provisional_promotional_hold is False


def test_definitive_opt_out_does_not_need_provisional_hold():
    decision = asyncio.run(decide("Remova meu telefone da lista", "Campanha: presente", [], StubClassifier(InterestCategory.NAO_CONTATAR)))
    assert decision.provisional_promotional_hold is False
