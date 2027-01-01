import csv
from pathlib import Path

from app.services.curated_classification_examples import curated_examples

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def test_curated_lookup_returns_matching_example_with_label() -> None:
    result = curated_examples(
        "Tá caro, mas se fizer 10% de desconto eu levo",
        "Oferta de café em caixa",
    )

    assert result
    assert result[0][1] == "INTERESSADO"
    assert "contexto: Oferta de café em caixa" in result[0][0]


def test_evaluation_examples_are_not_loaded_into_runtime_lookup() -> None:
    result = curated_examples(
        "Nossa, que oferta maravilhosa, vou correr aí agora 🙄",
        "Oferta de fardo de arroz 30kg",
    )

    assert all("Nossa, que oferta maravilhosa" not in sample for sample, _ in result)


def test_training_and_evaluation_splits_are_disjoint_and_complete() -> None:
    def read(filename: str) -> list[dict[str, str]]:
        with (DATA_DIR / filename).open(encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file, delimiter=";"))

    train = read("classificacao_dificil_treino.csv")
    evaluation = read("classificacao_dificil_avaliacao.csv")
    train_messages = {row["resposta_cliente"] for row in train}
    evaluation_messages = {row["resposta_cliente"] for row in evaluation}

    assert len(train) == 20
    assert len(evaluation) == 5
    assert train_messages.isdisjoint(evaluation_messages)
    assert "Agora não, me chama de novo no ano que vem" in train_messages
    assert all(row["classificacao"] for row in train + evaluation)
