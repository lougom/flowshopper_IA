from fastapi.testclient import TestClient

from mocks.site_mock import lot
from src.api.api import app
from src.events import Store, store

client = TestClient(app)


def test_les_evenements_du_mock_sont_tous_acceptes():
    r = client.post("/events", json={"events": lot()})
    assert r.json() == {"accepted": 7, "rejected": []}


def test_l_effacement_survit_au_redemarrage():
    client.delete("/villagers/V-0001")
    # Un nouveau Store relit le fichier, comme après un redémarrage
    assert "V-0001" in Store(store.fichier).effaces


def test_request_id_different_a_chaque_reponse():
    un = client.get("/reco/popular").headers["X-Request-Id"]
    deux = client.get("/reco/popular").headers["X-Request-Id"]
    assert un != deux


def test_recherche_reordonnee_met_les_habitudes_devant():
    habituel = client.get("/reco/usual", params={"villager_id": "V-0002", "k": 1}).json()
    prefere = habituel[0]["product_id"]
    autres = [p for p in ["FS-0001", "FS-0002", "FS-0003"] if p != prefere]
    r = client.post("/reco/search-reorder", json={
        "villagerId": "V-0002", "query": "pain", "productIds": [*autres, prefere, "FS-9999"],
    })
    assert r.status_code == 200
    ids = [s["product_id"] for s in r.json()]
    assert ids[0] == prefere
    assert sorted(ids) == sorted([*autres, prefere, "FS-9999"])   # même contenu, autre ordre
