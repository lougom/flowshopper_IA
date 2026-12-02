import pandas as pd
import pytest

from src.models import cold_start
from src.models.cold_start import Model


@pytest.fixture(autouse=True)
def sans_filtre(monkeypatch):
    # Les tests ne dépendent pas des CSV : le filtre allergènes ne retire rien
    monkeypatch.setattr(cold_start, "filters", lambda table, villager_id: table)


def modele(preferences=None):
    history = pd.DataFrame({
        "order_id": ["o1", "o2", "o3", "o4"],
        "user_id": ["1", "1", "2", "2"],
        "product_id": ["A", "A", "B", "C"],
        "order_date": ["2026-01-01", "2026-01-08", "2026-01-02", "2026-01-03"],
        "quantity": [2, 2, 3, 1],
    })
    catalog = pd.DataFrame({
        "id": ["A", "B", "C"],
        "name": ["Steak", "Pain", "Pommes"],
        "category": ["Food", "Food", "Food"],
        "subcategory": ["Meat & Fish", "Bakery", "Fruits & Vegetables"],
        "labels": ["", "vegan", "vegan"],
    })
    m = Model()
    m.fit(history, catalog, preferences)
    return m


def test_nouveau_villageois_recoit_les_populaires():
    result = modele().recommend("inconnu", k=3)
    assert [s["product_id"] for s in result] == ["A", "B", "C"]
    assert result[0]["reason"].startswith("Nouveau sur l'île")


def test_categorie_preferee_passe_devant():
    prefs = pd.DataFrame({"user_id": ["9"], "declared_diets": [None],
                          "favorite_categories": ["Bakery"]})
    result = modele(prefs).recommend("9", k=3)
    assert result[0]["product_id"] == "B"
    assert "Bakery" in result[0]["reason"]


def test_regime_vegan_retire_les_produits_sans_label():
    prefs = pd.DataFrame({"user_id": ["9"], "declared_diets": ["vegan"],
                          "favorite_categories": [None]})
    ids = [s["product_id"] for s in modele(prefs).recommend("9", k=3)]
    assert "A" not in ids


def test_seuil_de_cold_start():
    m = modele()
    assert m.est_nouveau("inconnu")
    assert m.est_nouveau(None)
    assert m.est_nouveau("1")  # 2 commandes < seuil
