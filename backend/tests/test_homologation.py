from decimal import Decimal

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api import security
from app.schemas.catalog import OfertaCreate, ProdutoCreate
from app.schemas.conversations import ClienteCreate
from app.services.campaigns import CampaignCompositionItem, compose_campaign_message


def test_cliente_normalizes_brazilian_phone_and_requires_explicit_test_authorization() -> None:
    cliente = ClienteCreate(nome="Teste", telefone_e164="+5511999990000", autorizado_mensagens_teste=True)
    assert cliente.autorizado_mensagens_teste
    assert ClienteCreate(nome="Formatado", telefone_e164="(11) 99999-0000").telefone_e164 == "+5511999990000"
    assert not ClienteCreate(nome="Sem consentimento", telefone_e164="11999990000").autorizado_mensagens_teste
    with pytest.raises(ValidationError):
        ClienteCreate(nome="Invalido", telefone_e164="123")


def test_prices_cannot_be_negative() -> None:
    with pytest.raises(ValidationError):
        ProdutoCreate(codigo="X", descricao="Produto", unidade_embalagem="un", preco_referencia=-1)
    with pytest.raises(ValidationError):
        OfertaCreate(produto_id="00000000-0000-0000-0000-000000000001", preco_promocional=-1, descricao_comercial="Oferta")


def test_campaign_composition_uses_reference_and_promotional_prices() -> None:
    message = compose_campaign_message("Confira as ofertas:", [CampaignCompositionItem("P001", "Café Premium", "CX 12 UN", Decimal("120.00"), Decimal("89.90"), "Oferta especial")])
    assert "P001 — Café Premium" in message
    assert "Embalagem: CX 12 UN" in message
    assert "De R$ 120,00 por R$ 89,90" in message
    assert "Oferta especial" in message


def test_campaign_composition_supports_multiple_items_and_no_offer() -> None:
    message = compose_campaign_message("Confira:", [CampaignCompositionItem("P001", "Café", "UN", Decimal("10.00"), None, "Café"), CampaignCompositionItem("P002", "Açúcar", "FD", Decimal("20.00"), Decimal("17.50"), "Oferta")])
    assert "P001 — Café" in message
    assert "Preço: R$ 10,00" in message
    assert "P002 — Açúcar" in message
    assert "De R$ 20,00 por R$ 17,50" in message


def test_admin_dependency_rejects_missing_or_invalid_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security, "get_settings", lambda: type("Settings", (), {"admin_token": "segredo"})())
    with pytest.raises(HTTPException) as missing:
        security.require_admin(None)
    assert missing.value.status_code == 401
    with pytest.raises(HTTPException) as invalid:
        security.require_admin("errado")
    assert invalid.value.status_code == 401
    assert security.require_admin("segredo") is None


def test_session_requires_csrf_for_state_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security, "get_settings", lambda: type("Settings", (), {"admin_token": "segredo", "session_ttl_seconds": 60})())
    session_id, csrf = security.create_session()
    request = type("Request", (), {"method": "POST"})()
    assert security.require_session(request, session_id, csrf).role == "ADMINISTRADOR"
    with pytest.raises(HTTPException) as invalid:
        security.require_session(request, session_id, "invalid")
    assert invalid.value.status_code == 403
