from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import security
from app.main import app
from app.schemas.catalog import CampanhaItemRead
from app.schemas.conversations import ContextoComercialRead
from app.services.users import hash_password, verify_password


def test_password_uses_argon2id_and_never_matches_plaintext() -> None:
    password_hash = hash_password("uma-senha-ficticia-segura")
    assert password_hash.startswith("$argon2id$")
    assert verify_password("uma-senha-ficticia-segura", password_hash)
    assert not verify_password("senha-incorreta", password_hash)
    assert not verify_password("qualquer", None)


def test_session_preserves_user_context_and_logout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security, "get_settings", lambda: type("Settings", (), {"session_ttl_seconds": 60, "session_cookie_secure": False})())
    context = security.SessionContext(user_id="usuario-ficticio", username="vendedor", name="Vendedor Teste", role="VENDEDOR")
    session_id, csrf = security.create_session(context)
    request = type("Request", (), {"method": "GET"})()
    assert security.require_session(request, session_id, csrf) == context
    security.revoke_session(session_id)
    with pytest.raises(HTTPException) as error:
        security.require_session(request, session_id, csrf)
    assert error.value.status_code == 401


def test_expired_session_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security, "get_settings", lambda: type("Settings", (), {"session_ttl_seconds": -1, "session_cookie_secure": False})())
    session_id, csrf = security.create_session()
    request = type("Request", (), {"method": "GET"})()
    with pytest.raises(HTTPException) as error:
        security.require_session(request, session_id, csrf)
    assert error.value.status_code == 401


def test_login_rate_limit_blocks_sixth_attempt() -> None:
    key = "teste-rate-limit"
    security._login_attempts.pop(key, None)
    for _ in range(5):
        security.record_login_failure(key)
    with pytest.raises(HTTPException) as error:
        security.enforce_login_limit(key)
    assert error.value.status_code == 429
    security._login_attempts[key] = [datetime.now(UTC) - timedelta(minutes=16)]


def test_role_dependency_rejects_vendor_from_admin_routes() -> None:
    admin_dependency = security.require_role("ADMINISTRADOR")
    vendor = security.SessionContext(user_id="vendedor", username="vendedor", name="Vendedor", role="VENDEDOR")
    administrator = security.SessionContext(user_id="admin", username="admin", name="Administrador", role="ADMINISTRADOR")
    with pytest.raises(HTTPException) as error:
        admin_dependency(vendor)
    assert error.value.status_code == 403
    assert admin_dependency(administrator) == administrator


def test_vendor_session_is_valid_for_read_context_but_not_admin_write() -> None:
    vendor = security.SessionContext(user_id="vendedor", username="vendedor", name="Vendedor", role="VENDEDOR")
    assert security.require_role("ADMINISTRADOR", "VENDEDOR")(vendor) == vendor
    with pytest.raises(HTTPException) as error:
        security.require_role("ADMINISTRADOR")(vendor)
    assert error.value.status_code == 403


def test_current_session_serializes_required_password_change_as_boolean() -> None:
    context = security.SessionContext(
        user_id="admin-ficticio",
        username="denis.oracio",
        name="Denis Oracio",
        role="ADMINISTRADOR",
        must_change_password=True,
    )
    app.dependency_overrides[security.require_session] = lambda: context
    try:
        response = TestClient(app).get("/auth/me")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["troca_senha_obrigatoria"] is True


def test_campaign_snapshots_and_commercial_context_contract_preserve_historical_values() -> None:
    item = CampanhaItemRead(
        id="00000000-0000-0000-0000-000000000001",
        campanha_id="00000000-0000-0000-0000-000000000002",
        produto_id="00000000-0000-0000-0000-000000000003",
        oferta_id=None,
        codigo_snapshot="P-TESTE",
        descricao_snapshot="Produto fictício",
        unidade_snapshot="CX 10 UN",
        preco_referencia_snapshot="123.45",
        preco_promocional_snapshot=None,
        texto_snapshot="Produto fictício",
    )
    context = ContextoComercialRead(campanha=None, produtos=[])
    assert item.preco_referencia_snapshot == Decimal("123.45")
    assert item.codigo_snapshot == "P-TESTE"
    assert context.campanha is None
    assert context.produtos == []
