import pytest
from pydantic import ValidationError

from app.schemas.conversations import ClassificacaoRevisaoCreate


def test_review_starts_at_version_zero_for_compare_and_swap() -> None:
    revision = ClassificacaoRevisaoCreate(categoria_corrigida="INDEFINIDO")
    assert revision.versao_base == 0


def test_review_rejects_negative_base_version() -> None:
    with pytest.raises(ValidationError):
        ClassificacaoRevisaoCreate(categoria_corrigida="INDEFINIDO", versao_base=-1)
