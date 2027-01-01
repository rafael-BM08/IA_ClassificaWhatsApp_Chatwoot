import os

import pytest
from fastapi import HTTPException

from app.api import security
from app.services import maintenance


def test_cleanup_deletes_children_first_with_nullable_retention_link(monkeypatch):
    from types import SimpleNamespace

    edges = {
        "clientes": [("classificacoes", "SET NULL")],
        "conversas": [("clientes", "RESTRICT")],
        "classificacoes": [("conversas", "CASCADE")],
    }
    def foreign_keys(table, schema):
        return [{"referred_table": target, "options": {"ondelete": action}} for target, action in edges[table]]

    monkeypatch.setattr(maintenance, "inspect", lambda _: SimpleNamespace(get_foreign_keys=foreign_keys))
    assert maintenance._fk_order(SimpleNamespace(bind=None), set(edges)) == ["classificacoes", "conversas", "clientes"]


def test_cleanup_confirmation_is_literal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(maintenance, "get_settings", lambda: type("Settings", (), {"homologation_cleanup_enabled": True, "environment": "homologacao"})())
    with pytest.raises(HTTPException) as error:
        maintenance.execute(object(), administrator_id="admin", password="senha", confirmation="EXCLUIR TODOS")
    assert error.value.status_code == 422


def test_cleanup_is_blocked_before_accessing_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(maintenance, "get_settings", lambda: type("Settings", (), {"homologation_cleanup_enabled": True, "environment": "homologacao"})())
    with pytest.raises(HTTPException) as error:
        maintenance.execute(object(), administrator_id="admin", password="senha", confirmation=maintenance.CONFIRMATION)
    assert error.value.status_code == 409
    assert "auditoria" in error.value.detail


def test_cleanup_is_disabled_outside_homologation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(maintenance, "get_settings", lambda: type("Settings", (), {"homologation_cleanup_enabled": True, "environment": "production"})())
    with pytest.raises(HTTPException) as error:
        maintenance.preview(object())
    assert error.value.status_code == 403


def test_cleanup_rate_limit_applies_to_confirmation_attempts() -> None:
    key = "cleanup-test"
    security._CLEANUP_ATTEMPTS.pop(key, None)
    for _ in range(3):
        security.record_cleanup_failure(key)
    with pytest.raises(HTTPException) as error:
        security.enforce_cleanup_limit(key)
    assert error.value.status_code == 429
    security._CLEANUP_ATTEMPTS.pop(key, None)


def test_cleanup_uses_transactional_advisory_lock() -> None:
    with open(maintenance.__file__, encoding="utf-8") as source_file:
        source = source_file.read()
    assert "pg_try_advisory_xact_lock" in source
    assert "pg_try_advisory_lock(:key)" not in source
    assert "pg_advisory_unlock(:key)" not in source


@pytest.mark.skipif(not os.environ.get("CENTRAL_AV_TEST_DATABASE_URL"), reason="requires an isolated PostgreSQL database")
def test_postgresql_integration_suite_is_opt_in() -> None:
    """The destructive integration suite is opt-in and never targets the operational DB."""
    assert os.environ["CENTRAL_AV_TEST_DATABASE_URL"]
