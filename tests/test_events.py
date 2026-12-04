from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from src.api import api as api_module
from src.api.api import app
from src.events import store

client = TestClient(app)


@pytest.fixture(autouse=True)
def vide():
    store.clear()
    yield
    store.clear()


def maintenant(decalage=timedelta(0)):
    return (datetime.now(UTC) + decalage).isoformat().replace("+00:00", "Z")


def evenement(**surcharge):
    base = {
        "id": "e1", "type": "product_viewed", "purpose": "personalization",
        "occurredAt": maintenant(), "villagerId": "V-0001", "sessionId": "s1",
        "simulated": False,
        "payload": {"productId": "FS-0001", "source": "catalog"},
    }
    return {**base, **surcharge}


def envoyer(*evenements):
    return client.post("/events", json={"events": list(evenements)})


def test_evenement_accepte():
    r = envoyer(evenement())
    assert r.status_code == 202
    assert r.json() == {"accepted": 1, "rejected": []}
    assert len(store.events) == 1


def test_doublon_ignore_mais_compte_comme_accepte():
    envoyer(evenement())
    r = envoyer(evenement())
    assert r.json() == {"accepted": 1, "rejected": []}
    assert len(store.events) == 1


@pytest.mark.parametrize("evt, raison", [
    (evenement(type="inconnu"), "unknown_type"),
    (evenement(purpose="analytics"), "invalid_schema"),
    (evenement(payload={"source": "catalog"}), "invalid_schema"),
    (evenement(payload={"productId": "FS-9999", "source": "catalog"}), "unknown_product"),
    (evenement(villagerId="V-9999"), "unknown_villager"),
    (evenement(villagerId=None), "consent_missing"),
    (evenement(occurredAt=maintenant(timedelta(days=-8))), "too_old"),
    (evenement(occurredAt=maintenant(timedelta(minutes=10))), "too_old"),
])
def test_rejets(evt, raison):
    r = envoyer(evt)
    assert r.status_code == 202
    assert r.json() == {"accepted": 0, "rejected": [{"id": "e1", "reason": raison}]}


def test_order_paid_sans_villageois_est_accepte():
    evt = evenement(type="order_paid", villagerId=None, payload={
        "orderId": "O-S-1", "totalBells": 173,
        "items": [{"productId": "FS-0001", "quantity": 1, "unitPriceBells": 173}],
    })
    assert envoyer(evt).json()["accepted"] == 1


def test_lot_trop_gros_refuse():
    r = client.post("/events", json={"events": [evenement(id=str(i)) for i in range(101)]})
    assert r.status_code == 422


def test_ignorer_retire_le_produit_pour_cette_feature():
    avant = client.get("/reco/popular", params={"k": 3}).json()
    cible = avant[0]["product_id"]
    envoyer(evenement(
        type="recommendation_dismissed",
        payload={"feature": "trending", "requestId": "r1", "productId": cible},
    ))
    apres = client.get("/reco/popular", params={"k": 3, "villager_id": "V-0001"}).json()
    assert cible not in [s["product_id"] for s in apres]
    assert len(apres) == 3
    # Un autre villageois le voit toujours
    autre = client.get("/reco/popular", params={"k": 3, "villager_id": "V-0002"}).json()
    assert cible in [s["product_id"] for s in autre]


def test_rupture_retire_puis_remet_le_produit():
    cible = client.get("/reco/popular", params={"k": 1}).json()[0]["product_id"]
    r = client.put(f"/products/{cible}/availability",
                   json={"available": False, "stock": 0, "updatedAt": maintenant()})
    assert r.status_code == 204
    assert cible not in [s["product_id"] for s in client.get("/reco/popular", params={"k": 5}).json()]
    client.put(f"/products/{cible}/availability",
               json={"available": True, "stock": 10, "updatedAt": maintenant(timedelta(seconds=1))})
    assert client.get("/reco/popular", params={"k": 1}).json()[0]["product_id"] == cible


def test_disponibilite_produit_inconnu():
    r = client.put("/products/FS-9999/availability",
                   json={"available": False, "stock": 0, "updatedAt": maintenant()})
    assert r.status_code == 404


def test_profil_remplace_les_allergenes_du_csv():
    profil = {"diets": [], "allergens": ["milk", "gluten", "eggs", "nuts", "peanuts", "soy"],
              "favoriteCategories": [], "suggestionCount": 3, "source": "signup",
              "updatedAt": maintenant()}
    assert client.put("/villagers/V-1001", json=profil).status_code == 204
    # Le villageois est maintenant connu : ses événements sont acceptés
    assert envoyer(evenement(villagerId="V-1001")).json()["accepted"] == 1
    sans = client.get("/reco/popular", params={"k": 20}).json()
    avec = client.get("/reco/popular", params={"k": 20, "villager_id": "V-1001"}).json()
    assert len(avec) == 20
    assert [s["product_id"] for s in avec] != [s["product_id"] for s in sans]


def test_allergenes_dans_la_requete_sans_villageois():
    r = client.get("/reco/popular", params={"k": 5, "allergens": "milk,gluten"})
    ids = [s["product_id"] for s in r.json()]
    allergenes = api_module.catalog.set_index("id")["allergens"]
    for pid in ids:
        # Un produit aux allergènes inconnus n'est pas proposé non plus
        assert isinstance(allergenes[pid], str)
        assert not {"milk", "gluten"} & set(allergenes[pid].split("|"))


def test_effacement_est_idempotent_et_vide_les_donnees():
    envoyer(evenement())
    assert client.delete("/villagers/V-0001").status_code == 204
    assert client.delete("/villagers/V-0001").status_code == 204
    assert store.events == []
    assert client.get("/reco/usual", params={"villager_id": "V-0001"}).status_code == 404
    assert envoyer(evenement(id="e2")).json()["rejected"][0]["reason"] == "unknown_villager"
    # Inconnu : succès aussi
    assert client.delete("/villagers/V-4242").status_code == 204


def test_retrait_du_profil_garde_l_identifiant_valide():
    envoyer(evenement())
    assert client.delete("/villagers/V-0001/profile").status_code == 204
    assert store.events == []
    assert envoyer(evenement(id="e2")).json()["accepted"] == 1


def test_k_hors_plage():
    assert client.get("/reco/popular", params={"k": 0}).status_code == 422
    assert client.get("/reco/popular", params={"k": 51}).status_code == 422
    assert client.get("/reco/usual", params={"villager_id": "V-0001", "k": 51}).status_code == 422
    assert client.get("/reco/usual").status_code == 422


def test_modele_indisponible(monkeypatch):
    def casse(*args, **kwargs):
        raise RuntimeError("panne")
    monkeypatch.setattr(api_module.popular, "recommend", casse)
    r = client.get("/reco/popular")
    assert r.status_code == 503
    assert r.json() == {"detail": "Modèle indisponible"}


def test_nouveau_villageois_recoit_le_cold_start():
    profil = {"diets": [], "allergens": [], "favoriteCategories": ["Bakery"],
              "suggestionCount": 5, "source": "signup", "updatedAt": maintenant()}
    client.put("/villagers/V-1002", json=profil)
    r = client.get("/reco/for-you", params={"villager_id": "V-1002", "k": 3}).json()
    assert len(r) == 3
    assert all(s["reason"].startswith("Nouveau sur l'île") for s in r)
