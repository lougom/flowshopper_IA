import pandas as pd
import pytest

from src.models import buy_again
from src.models.buy_again import Model, jeu_de_donnees, preparer


@pytest.fixture(autouse=True)
def sans_filtre(monkeypatch):
    # Les tests ne dépendent pas des CSV : le filtre allergènes ne retire rien
    monkeypatch.setattr(buy_again, "filters", lambda table, villager_id, allergenes=None: table)


def donnees():
    # 12 villageois, une commande par semaine pendant 30 semaines :
    # A à chaque fois, B une fois sur trois, C une seule fois
    lignes = []
    for u in range(12):
        for semaine in range(30):
            date = pd.Timestamp("2026-01-01") + pd.Timedelta(weeks=semaine, days=u % 3)
            panier = ["A"]
            if semaine % 3 == u % 3:
                panier.append("B")
            if semaine == u:
                panier.append("C")
            lignes += [(f"V-{u}", pid, str(date.date()), 1) for pid in panier]
    history = pd.DataFrame(lignes, columns=["user_id", "product_id", "order_date", "quantity"])
    catalog = pd.DataFrame({"id": ["A", "B", "C"], "name": ["Pain", "Lait", "Sel"]})
    return history, catalog


def test_buy_again_propose_les_produits_reguliers():
    model = Model()
    model.fit(*donnees())

    result = model.recommend("V-1", k=10)

    assert result[0]["product_id"] == "A"
    # C n'a été acheté qu'une fois, il y a longtemps : sous le seuil, on ne le propose pas
    assert "C" not in [s["product_id"] for s in result]
    assert set(result[0]) == {"product_id", "score", "reason"}
    assert "Pain" in result[0]["reason"]


def test_buy_again_pas_de_fuite_de_donnees():
    history, _ = donnees()
    history = preparer(history)
    debut = pd.Timestamp("2026-06-01")

    table = jeu_de_donnees(history, debut, debut + pd.Timedelta(days=21))

    # On change tout ce qui vient après la coupure : les features ne doivent pas bouger
    modifie = history.copy()
    modifie.loc[modifie["order_date"] >= debut, "quantity"] = 99
    autre = jeu_de_donnees(modifie, debut, debut + pd.Timedelta(days=21))

    pd.testing.assert_frame_equal(table[buy_again.FEATURES], autre[buy_again.FEATURES])
    assert (table["jours_depuis"] > 0).all()


def test_buy_again_seuil_de_confiance():
    model = Model()
    model.fit(*donnees())
    model.seuils[model.choisi] = 1.01  # seuil impossible à atteindre

    assert model.recommend("V-1", k=10) == []


def test_buy_again_peu_de_donnees_et_villageois_inconnu():
    history = pd.DataFrame({
        "user_id": ["1", "1"],
        "product_id": ["A", "A"],
        "order_date": ["2026-01-01", "2026-01-08"],
        "quantity": [1, 1],
    })
    model = Model()
    model.fit(history, pd.DataFrame({"id": ["A"], "name": ["Pain"]}))

    # Trop peu de données pour apprendre : repli sur la fréquence
    assert model.recommend("1", k=5)[0]["score"] == 1.0
    assert model.recommend("99", k=5) == []
    assert model.recommend(None, k=5) == []
