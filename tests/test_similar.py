import pandas as pd
import pytest

from src.models import similar
from src.models.similar import Model, sans_taille


@pytest.fixture(autouse=True)
def sans_filtre(monkeypatch):
    # Les tests ne dépendent pas des CSV : le filtre allergènes ne retire rien
    monkeypatch.setattr(similar, "filters", lambda table, villager_id: table)


def catalogue():
    colonnes = ["id", "name", "brand", "category", "subcategory", "description",
                "unit_price_bells", "unit_price_basis", "sugars_g"]
    lignes = [
        ("1", "Acme Whole milk 1 L", "Acme", "Food", "Dairy",
         "Fresh whole milk", 100, "per L", 5),
        ("2", "Acme Whole milk 2 L", "Acme", "Food", "Dairy",
         "Fresh whole milk", 90, "per L", 5),
        ("3", "Bio Skimmed milk 1 L", "Bio", "Food", "Dairy",
         "Fresh skimmed milk", 150, "per L", 5),
        ("4", "Bio Salted crisps 150 g", "Bio", "Food", "Snacks",
         "Crunchy potato crisps", 800, "per kg", 1),
        ("5", "Zoo Milk treats for cats 100 g", "Zoo", "Pet", "Pet",
         "Milk treats for cats", 100, "per kg", 5),
    ]
    return pd.DataFrame(lignes, columns=colonnes)


def recommander(product_id, k=10):
    model = Model()
    model.fit(None, catalogue())
    return model.recommend(None, k=k, context={"product_id": product_id})


def test_sans_taille():
    assert sans_taille("Acme Whole milk 1.5 L") == sans_taille("Acme Whole milk 2 L")
    assert sans_taille("Acme Eggs pack of 6") == sans_taille("Acme Eggs pack of 12")
    assert sans_taille("Acme Gloves size S 1 piece") == sans_taille("Acme Gloves size M 1 piece")
    assert sans_taille("Acme 30 L trash bags pack of 20") == "acme trash bags"


def test_similar_exclut_le_produit_ses_autres_tailles_et_les_autres_categories():
    result = recommander("1")

    assert [s["product_id"] for s in result] == ["3", "4"]
    assert result[0]["reason"].startswith("Proche de Acme Whole milk 1 L : même rayon")
    assert "plus cher au litre" in result[0]["reason"]


def test_similar_ne_compare_pas_kilo_et_litre():
    # Le produit 4 est au kilo, le produit 1 au litre : aucune remarque sur le prix
    raison = recommander("1")[1]["reason"]

    assert "cher" not in raison


def test_similar_produit_inconnu_ou_absent():
    model = Model()
    model.fit(None, catalogue())

    assert model.recommend(None, context={"product_id": "999"}) == []
    assert model.recommend(None) == []
