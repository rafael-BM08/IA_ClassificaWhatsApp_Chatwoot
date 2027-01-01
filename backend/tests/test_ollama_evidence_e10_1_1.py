import asyncio
import uuid

import pytest

from app.core.enums import InterestCategory
from app.integrations.ai import ollama
from app.services.classification_examples import corrected_examples


@pytest.mark.parametrize(
    ("message", "model_answer", "expected"),
    [
        ("Meu celular está com problema.", "SEM_INTERESSE", InterestCategory.INDEFINIDO),
        ("Quem está falando?", "INTERESSADO", InterestCategory.INDEFINIDO),
        ("Ainda tem ofertas?", "INTERESSADO", InterestCategory.INTERESSADO),
        ("Ainda tem oferta?", "INTERESSADO", InterestCategory.INTERESSADO),
        ("Não quero receber ofertas.", "INTERESSADO", InterestCategory.NAO_CONTATAR),
        ("Não quero", "NAO_CONTATAR", InterestCategory.SEM_INTERESSE),
        ("Não tenho demanda", "NAO_CONTATAR", InterestCategory.SEM_INTERESSE),
        ("O preço de ontem estava errado.", "INTERESSADO", InterestCategory.INDEFINIDO),
        ("Não me mande mais anúncios.", "NAO_CONTATAR", InterestCategory.NAO_CONTATAR),
        ("Não quero a oferta", "NAO_CONTATAR", InterestCategory.SEM_INTERESSE),
        ("Não quero mais anúncios", "NAO_CONTATAR", InterestCategory.NAO_CONTATAR),
        ("Não me ligue mais", "NAO_CONTATAR", InterestCategory.NAO_CONTATAR),
        ("Me passa a proposta", "INTERESSADO", InterestCategory.INTERESSADO),
        ("Quero cancelar a cotação", "SEM_INTERESSE", InterestCategory.SEM_INTERESSE),
        ("Cancele a oferta", "SEM_INTERESSE", InterestCategory.SEM_INTERESSE),
    ],
)
def test_model_category_requires_message_evidence(monkeypatch, message, model_answer, expected):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": model_answer}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(ollama.httpx, "AsyncClient", FakeClient)
    result = asyncio.run(ollama.OllamaClassifier(evidence_policy=True).classify(message, "Campanha: presente"))
    assert result.category == expected
    assert result.needs_human_review == (expected == InterestCategory.INDEFINIDO)


@pytest.mark.parametrize("message", ["Me transfere", "Pode chamar alguém?", "Quero falar com o responsável."])
def test_direct_human_request_precedes_model(message):
    result = asyncio.run(ollama.OllamaClassifier().classify(message))
    assert result.category == InterestCategory.SOLICITOU_HUMANO
    assert result.raw_response == "deterministic:human_request"


def test_stop_talking_blocks_contact_before_model():
    result = asyncio.run(ollama.OllamaClassifier().classify("Pare de falar comigo"))
    assert result.category == InterestCategory.NAO_CONTATAR


def test_cancel_promotions_blocks_contact_before_model():
    result = asyncio.run(ollama.OllamaClassifier().classify("Cancele as propagandas"))
    assert result.category == InterestCategory.NAO_CONTATAR


@pytest.mark.parametrize(
    "message",
    [
        "Desative os avisos comerciais para mim.",
        "Retirem meu WhatsApp das campanhas.",
        "Não incluam este telefone em listas.",
        "Quero sair do cadastro de divulgação.",
    ],
)
def test_general_opt_out_requests_precede_model(message):
    result = asyncio.run(ollama.OllamaClassifier().classify(message))
    assert result.category == InterestCategory.NAO_CONTATAR
    assert result.raw_response == "deterministic:no_contact"


@pytest.mark.parametrize(
    "message",
    ["Me tira dessa lista.", "Para de mandar mensagem.", "Não me procurem mais.", "Não quero mais ser chamado por aqui."],
)
def test_explicit_opt_out_variations_precede_model(message):
    result = asyncio.run(ollama.OllamaClassifier().classify(message))
    assert result.category == InterestCategory.NAO_CONTATAR


@pytest.mark.parametrize(
    "message",
    [
        "Retira meu número da divulgação.",
        "Me exclui das promoções.",
        "Não quero mais receber nada.",
        "Não autorizo contato comercial.",
        "Não me inclua nas próximas campanhas.",
        "Não quero que vocês me chamem novamente.",
    ],
)
def test_broader_explicit_opt_out_requests_are_deterministic(message):
    result = asyncio.run(ollama.OllamaClassifier().classify(message))
    assert result.category == InterestCategory.NAO_CONTATAR
    assert result.raw_response == "deterministic:no_contact"


@pytest.mark.parametrize(
    "message",
    ["Me passa para uma pessoa.", "Coloca alguém para falar comigo.", "Pode chamar o responsável?"],
)
def test_explicit_human_variations_precede_model(message):
    result = asyncio.run(ollama.OllamaClassifier().classify(message))
    assert result.category == InterestCategory.SOLICITOU_HUMANO


@pytest.mark.parametrize(
    "message",
    [
        "Me passa para alguém responsável.",
        "Quero resposta de um consultor.",
        "Tem alguém do comercial?",
        "Pode colocar uma pessoa para me atender?",
        "Preciso conversar com o setor de vendas.",
        "Me encaminha para um atendente.",
    ],
)
def test_broader_human_requests_are_deterministic(message):
    result = asyncio.run(ollama.OllamaClassifier().classify(message))
    assert result.category == InterestCategory.SOLICITOU_HUMANO
    assert result.raw_response == "deterministic:human_request"


def test_corrected_examples_are_local_similar_and_non_identifying():
    class Result:
        def all(self):
            return [
                ("Não quero receber oferta", "NAO_CONTATAR"),
                ("Não quero receber oferta", "SEM_INTERESSE"),
                ("Não quero receber mensagens", "NAO_CONTATAR"),
                ("Manda preco", "SEM_INTERESSE"),
                ("Meu telefone é 11999999999", "NAO_CONTATAR"),
                ("Outro assunto", "INDEFINIDO"),
            ]

    class Session:
        def execute(self, statement):
            return Result()

    examples = corrected_examples(Session(), uuid.uuid4(), "Não quero receber mensagens")
    assert examples == [("nao quero receber mensagens", "NAO_CONTATAR")]
    assert corrected_examples(Session(), uuid.uuid4(), "Meu telefone é 11999999999") == []


def test_corrected_example_requires_evidence_for_corrected_category():
    class Result:
        def all(self):
            return [("manda preco", "SEM_INTERESSE"), ("nao quero oferta", "SEM_INTERESSE")]

    class Session:
        def execute(self, statement):
            return Result()

    assert corrected_examples(Session(), uuid.uuid4(), "Nao quero oferta") == [("nao quero oferta", "SEM_INTERESSE")]


def test_prompt_includes_reference_examples_before_customer_message():
    prompt = ollama.OllamaClassifier()._prompt(
        "Não tenho interesse", "Campanha: presente",
        [("nao tenho interesse", "SEM_INTERESSE"), ("quero falar com vendedor", "SOLICITOU_HUMANO"), ("terceiro exemplo", "INDEFINIDO")],
    )
    assert prompt.count("Exemplo de referência (considere o contexto):") == 3
    assert "terceiro exemplo" in prompt
    assert prompt.index("Exemplo de referência (considere o contexto):") < prompt.index("Mensagem do cliente:")


@pytest.mark.parametrize(
    "message",
    [
        "Quem pode me atender?",
        "Pode transferir para vendas?",
        "Me coloque com um consultor.",
        "Tem algum consultor disponível?",
        "Alguém da equipe pode me ajudar?",
        "Preciso falar com o responsável comercial.",
        "Há alguém do comercial para conversar?",
        "Um vendedor pode retornar?",
        "Pode conectar meu atendimento a um consultor?",
    ],
)
def test_explicit_human_requests_are_deterministic(message):
    result = asyncio.run(ollama.OllamaClassifier().classify(message))
    assert result.category == InterestCategory.SOLICITOU_HUMANO
    assert result.raw_response == "deterministic:human_request"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Você sabe quem é o vendedor?", InterestCategory.INDEFINIDO),
        ("O vendedor esteve aqui ontem.", InterestCategory.INDEFINIDO),
        ("Não quero falar com vendedor.", InterestCategory.SEM_INTERESSE),
        ("Qual o nome do responsável?", InterestCategory.INDEFINIDO),
        ("O vendedor anterior informou outro preço.", InterestCategory.INDEFINIDO),
    ],
)
def test_human_words_without_request_do_not_trigger_human(monkeypatch, message, expected):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": "INDEFINIDO"}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(ollama.httpx, "AsyncClient", FakeClient)
    result = asyncio.run(ollama.OllamaClassifier().classify(message))
    assert result.category == expected


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Está caro, consegue melhorar?", InterestCategory.INTERESSADO),
        ("Hoje não vou comprar, mas me mande o preço.", InterestCategory.INTERESSADO),
        ("Já tenho fornecedor, mas quero comparar.", InterestCategory.INTERESSADO),
        ("Se melhorar o valor, levo duas caixas.", InterestCategory.INTERESSADO),
        ("Não compro agora, talvez no próximo mês.", InterestCategory.INDEFINIDO),
    ],
)
def test_negotiation_or_postponement_is_not_definitive_refusal(message, expected):
    result = asyncio.run(ollama.OllamaClassifier().classify(message, "Campanha: presente"))
    assert result.category == expected


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Essa oferta não serve para mim.", InterestCategory.SEM_INTERESSE),
        ("Já tenho fornecedor.", InterestCategory.SEM_INTERESSE),
        ("Esse produto não atende minha necessidade.", InterestCategory.SEM_INTERESSE),
        ("Não gostei do preço, consegue melhorar?", InterestCategory.INTERESSADO),
        ("Já tenho fornecedor, mas quanto fica a caixa?", InterestCategory.INTERESSADO),
        ("Não tenho interesse nessa oferta, mas quero conhecer outros produtos.", InterestCategory.INTERESSADO),
        ("Não pretendo avançar com a compra.", InterestCategory.SEM_INTERESSE),
        ("Minha demanda já foi atendida.", InterestCategory.SEM_INTERESSE),
    ],
)
def test_commercial_refusal_and_mixed_intent_patterns(message, expected):
    result = asyncio.run(ollama.OllamaClassifier().classify(message, "Campanha: presente"))
    assert result.category == expected
