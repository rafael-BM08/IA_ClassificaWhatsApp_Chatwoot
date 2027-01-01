import asyncio

from app.core.enums import ConversationState, InterestCategory
from app.core.state_machine import can_transition, transition
from app.integrations.ai.ollama import OllamaClassifier

MESSAGES = [
    ("Tenho interesse", InterestCategory.INTERESSADO),
    ("Pode me enviar preço?", InterestCategory.INTERESSADO),
    ("Quero comprar", InterestCategory.INTERESSADO),
    ("Me manda a proposta", InterestCategory.INTERESSADO),
    ("Tem disponibilidade?", InterestCategory.INTERESSADO),
    ("Gostaria de cotar", InterestCategory.INTERESSADO),
    ("Como faço o pedido?", InterestCategory.INTERESSADO),
    ("Pode separar para mim?", InterestCategory.INTERESSADO),
    ("Quero saber mais", InterestCategory.INTERESSADO),
    ("Qual o valor?", InterestCategory.INTERESSADO),
    ("Não tenho interesse", InterestCategory.SEM_INTERESSE),
    ("Agora não preciso", InterestCategory.SEM_INTERESSE),
    ("Obrigado, mas não", InterestCategory.SEM_INTERESSE),
    ("Já comprei de outro fornecedor", InterestCategory.SEM_INTERESSE),
    ("Pode deixar para depois", InterestCategory.SEM_INTERESSE),
    ("Sem interesse no momento", InterestCategory.SEM_INTERESSE),
    ("Não vou comprar", InterestCategory.SEM_INTERESSE),
    ("Não quero essa oferta", InterestCategory.NAO_CONTATAR),
    ("Parem de enviar mensagens", InterestCategory.NAO_CONTATAR),
    ("Remover meu contato", InterestCategory.NAO_CONTATAR),
    ("Não me contatem mais", InterestCategory.NAO_CONTATAR),
    ("Favor não enviar ofertas", InterestCategory.NAO_CONTATAR),
    ("Tira meu número da lista", InterestCategory.NAO_CONTATAR),
    ("Quero falar com alguém", InterestCategory.SOLICITOU_HUMANO),
    ("Chame um vendedor", InterestCategory.SOLICITOU_HUMANO),
    ("Preciso de atendimento humano", InterestCategory.SOLICITOU_HUMANO),
    ("Tem como falar com uma pessoa?", InterestCategory.SOLICITOU_HUMANO),
    ("Quero o responsável", InterestCategory.SOLICITOU_HUMANO),
    ("Me passa para o atendimento", InterestCategory.SOLICITOU_HUMANO),
    ("Oi", InterestCategory.INDEFINIDO),
    ("ok", InterestCategory.INDEFINIDO),
    ("hmm", InterestCategory.INDEFINIDO),
    ("???", InterestCategory.INDEFINIDO),
    ("talvez", InterestCategory.INDEFINIDO),
    ("kkkk", InterestCategory.INDEFINIDO),
    ("vou ver", InterestCategory.INDEFINIDO),
    ("manda ai", InterestCategory.INDEFINIDO),
    ("blz", InterestCategory.INDEFINIDO),
    ("depois respondo", InterestCategory.INDEFINIDO),
    ("Quero 10 unidades", InterestCategory.INTERESSADO),
    ("tem desconto?", InterestCategory.INTERESSADO),
    ("não quero desconto, obrigado", InterestCategory.NAO_CONTATAR),
    ("vendedor, por favor", InterestCategory.SOLICITOU_HUMANO),
    ("sem interesse rs", InterestCategory.SEM_INTERESSE),
    ("quero comprar mas preciso falar com pessoa", InterestCategory.SOLICITOU_HUMANO),
    ("Não contatar, já resolvi", InterestCategory.NAO_CONTATAR),
    ("cotação urgente", InterestCategory.INTERESSADO),
    ("nao tenho interesse", InterestCategory.SEM_INTERESSE),
    ("atendente agora", InterestCategory.SOLICITOU_HUMANO),
    ("??? quero preço", InterestCategory.INTERESSADO),
]


def test_fictitious_message_set_has_at_least_fifty_cases() -> None:
    assert len(MESSAGES) >= 50


def test_state_machine_rejects_inconsistent_transition() -> None:
    assert can_transition(ConversationState.AGUARDANDO_RESPOSTA, ConversationState.INTERESSE_DETECTADO)
    assert not can_transition(ConversationState.FINALIZADO, ConversationState.AGUARDANDO_HUMANO)
    assert transition(ConversationState.AGUARDANDO_RESPOSTA, ConversationState.INTERESSE_DETECTADO) == ConversationState.INTERESSE_DETECTADO


def test_deterministic_human_and_no_contact_rules() -> None:
    classifier = OllamaClassifier(endpoint="http://127.0.0.1:1")
    human = asyncio.run(classifier.classify("Quero falar com um atendente"))
    blocked = asyncio.run(classifier.classify("Parem de enviar ofertas"))
    assert human.category == InterestCategory.SOLICITOU_HUMANO
    assert blocked.category == InterestCategory.NAO_CONTATAR


def test_contextual_short_messages_and_negotiation() -> None:
    classifier = OllamaClassifier(endpoint="http://127.0.0.1:1")
    context = "Campanha: presente\nMensagem promocional: confira a oferta"
    assert asyncio.run(classifier.classify("Quero", context)).category == InterestCategory.INTERESSADO
    assert asyncio.run(classifier.classify("Gostei", context)).category == InterestCategory.INTERESSADO
    assert asyncio.run(classifier.classify("Consegue um desconto?", context)).category == InterestCategory.INTERESSADO
    assert asyncio.run(classifier.classify("Gostei, mas não quero receber mais mensagens", context)).category == InterestCategory.NAO_CONTATAR


def test_no_contact_variants_have_priority() -> None:
    classifier = OllamaClassifier(endpoint="http://127.0.0.1:1")
    for message in ("Remova meu número", "Tira meu contato", "Retire meu telefone da lista", "Chega de mensagens", "Exclua meu cadastro de ofertas"):
        result = asyncio.run(classifier.classify(message, "Campanha: presente"))
        assert result.category == InterestCategory.NAO_CONTATAR


def test_short_positive_message_without_campaign_context_is_not_universal_interest() -> None:
    result = asyncio.run(OllamaClassifier(endpoint="http://127.0.0.1:1").classify("Quero"))
    assert result.category == InterestCategory.INDEFINIDO
    assert result.needs_human_review


def test_ollama_failure_requires_human_review() -> None:
    result = asyncio.run(OllamaClassifier(endpoint="http://127.0.0.1:1", timeout=0.1).classify("Talvez"))
    assert result.category == InterestCategory.INDEFINIDO
    assert result.needs_human_review

