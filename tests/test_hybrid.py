import pandas as pd
import pytest

from src.models import hybrid
from src.models.hybrid import Model


@pytest.fixture(autouse=True)
def sans_filtre(monkeypatch):
    # Les tests ne dépendent pas des CSV : le filtre allergènes ne retire rien
    monkeypatch.setattr(hybrid, "filters", lambda table, villager_id, allergenes=None: table)


def donnees():
    history = pd.DataFrame({
        "user_id": ["1", "1", "1", "2", "2", "3"],
        "product_id": ["A", "A", "B", "A", "C", "C"],
        "order_date": ["2026-01-01", "2026-01-08", "2026-01-08",
                       "2026-01-02", "2026-01-02", "2026-01-03"],
        "quantity": [1, 1, 1, 1, 1, 1],
    })
    catalog = pd.DataFrame({
        "id": ["A", "B", "C"],
        "name": ["Acme Whole milk 1 L", "Acme Butter 250 g", "Acme Skimmed milk 1 L"],
        "brand": ["Acme"] * 3,
        "category": ["Food"] * 3,
        "subcategory": ["Dairy"] * 3,
        "description": ["Fresh whole milk", "Creamy butter", "Fresh skimmed milk"],
        "unit_price_bells": [100, 900, 100],
        "unit_price_basis": ["per L", "per kg", "per L"],
    })
    return history, catalog


def test_hybrid_melange_historique_et_nouveautes():
    model = Model()
    model.fit(*donnees())

    result = model.recommend("1", k=3)

    # A est son achat le plus fréquent ; C, jamais acheté, est aussi proposé
    assert result[0]["product_id"] == "A"
    assert result[0]["reason"] == "Vous l'achetez souvent (2 fois) : Acme Whole milk 1 L"
    assert "C" in [s["product_id"] for s in result]
    scores = [s["score"] for s in result]
    assert scores == sorted(scores, reverse=True)


def test_hybrid_respecte_k():
    model = Model()
    model.fit(*donnees())

    assert len(model.recommend("1", k=1)) == 1


def test_hybrid_villageois_sans_historique_recoit_les_populaires():
    model = Model()
    model.fit(*donnees())

    result = model.recommend("99", k=3)

    assert len(result) == 3
    assert all(s["reason"].startswith("Parmi les plus achetés") for s in result)
