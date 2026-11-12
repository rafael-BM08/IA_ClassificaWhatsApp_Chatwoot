import pytest
from pydantic import ValidationError

from app.core.enums import ConversationState
from app.core.state_machine import can_transition
from app.schemas.catalog import CampanhaCreate, OfertaCreate, ProdutoCreate
from app.schemas.conversations import ClienteCreate, ClienteUpdate


def test_phone_normalization_accepts_common_brazilian_formats() -> None:
    assert ClienteCreate(nome="  Cliente  Teste ", telefone_e164="(11) 99999-0000").telefone_e164 == "+5511999990000"
    assert ClienteUpdate(nome="Cliente", telefone_e164="005511999990000").telefone_e164 == "+5511999990000"


def test_phone_validation_rejects_short_values() -> None:
    with pytest.raises(ValidationError):
        ClienteCreate(nome="Inválido", telefone_e164="123")


def test_catalog_values_are_decimal_and_non_negative() -> None:
    product = ProdutoCreate(codigo="P-1", descricao="Produto", unidade_embalagem="UN", preco_referencia="10.50")
    assert str(product.preco_referencia) == "10.50"
    with pytest.raises(ValidationError):
        OfertaCreate(produto_id="00000000-0000-0000-0000-000000000001", preco_promocional="-0.01", descricao_comercial="Oferta")


def test_campaign_requires_message_and_state_has_terminal_guards() -> None:
    campaign = CampanhaCreate(nome="Oferta teste", mensagem="Mensagem simulada")
    assert campaign.mensagem
    assert not can_transition(ConversationState.FINALIZADO, ConversationState.ATENDIMENTO_HUMANO)
    assert not can_transition(ConversationState.NAO_CONTATAR, ConversationState.AGUARDANDO_RESPOSTA)
