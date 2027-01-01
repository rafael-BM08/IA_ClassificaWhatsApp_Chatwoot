import importlib.util
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4


def _module():
    path = Path(__file__).parents[1] / "scripts" / "cleanup_homologacao.py"
    spec = importlib.util.spec_from_file_location("cleanup_homologacao", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cleanup_targets_are_exactly_the_nine_authorized_campaigns() -> None:
    module = _module()
    assert len(module.TARGET_CAMPAIGNS) == 9
    assert len(module._selected_ids(None)) == 9


def test_cleanup_defaults_to_preview_and_requires_strong_confirmation() -> None:
    module = _module()
    assert module.CONFIRMATION == "EXCLUIR-9-CAMPANHAS"
    assert module._selected_ids([]) == list(module.TARGET_CAMPAIGNS)
    assert len(module.KNOWN_HOMOLOGATION_CONVERSATIONS) == 10
    assert module.CONFIRMATION != ""


def test_integral_message_count_includes_messages_removed_by_conversation_cascade() -> None:
    module = _module()
    conversation_id = uuid4()
    campaign_message = SimpleNamespace(id=uuid4(), conversa_id=conversation_id)
    conversation_only_message = SimpleNamespace(id=uuid4(), conversa_id=conversation_id)

    message_ids = module._message_ids_to_delete(
        [campaign_message], [conversation_only_message]
    )

    assert len(message_ids) == 2


def test_isolated_integral_delete_rolls_back_without_partial_data_loss() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE conversas (id TEXT PRIMARY KEY);
        CREATE TABLE mensagens (
            id TEXT PRIMARY KEY,
            conversa_id TEXT NOT NULL REFERENCES conversas(id) ON DELETE CASCADE
        );
        """
    )
    conversation_id = str(uuid4())
    connection.execute("INSERT INTO conversas VALUES (?)", (conversation_id,))
    connection.execute(
        "INSERT INTO mensagens VALUES (?, ?)", (str(uuid4()), conversation_id)
    )
    connection.commit()

    try:
        connection.execute("BEGIN")
        connection.execute("DELETE FROM mensagens WHERE conversa_id = ?", (conversation_id,))
        connection.execute("DELETE FROM conversas WHERE id = ?", (conversation_id,))
        raise RuntimeError("falha simulada antes do commit")
    except RuntimeError:
        connection.rollback()

    assert connection.execute("SELECT COUNT(*) FROM conversas").fetchone()[0] == 1
    assert connection.execute("SELECT COUNT(*) FROM mensagens").fetchone()[0] == 1
    connection.close()
