"""Guardas da limpeza pontual; não toca no banco operacional."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "limpar_historico_homologacao.py"
SPEC = importlib.util.spec_from_file_location("limpar_historico_homologacao", SCRIPT)
assert SPEC and SPEC.loader
cleanup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cleanup)


def test_cleanup_refuses_unmapped_tables() -> None:
    tables = set(cleanup.BASE_TARGETS) | set(cleanup.PRESERVED)
    with pytest.raises(RuntimeError, match="não mapeadas"):
        cleanup._targets(tables | {"nova_tabela"})


def test_cleanup_preserves_catalogue_and_audit() -> None:
    tables = set(cleanup.BASE_TARGETS) | set(cleanup.PRESERVED)
    targets = cleanup._targets(tables)
    assert "campanhas" in targets and "conversas" in targets
    assert not set(targets) & set(cleanup.PRESERVED)
    assert {"clientes", "produtos", "whatsapp_auditoria_envios"} <= set(cleanup.PRESERVED)


def test_cleanup_requires_all_expected_tables() -> None:
    tables = set(cleanup.BASE_TARGETS) | set(cleanup.PRESERVED)
    tables.remove("campanhas")
    with pytest.raises(RuntimeError, match="ausentes"):
        cleanup._targets(tables)
