import pytest
from fastapi.testclient import TestClient

from src.api.api import app
from src.events import store

client = TestClient(app)


@pytest.fixture(autouse=True)
def vide():
    store.clear()
    yield
    store.clear()


def test_events_acceptes():
    corps = [{"villager_id": "V-0001", "product_id": "FS-0012",
              "type": "achat", "date": "2026-11-28"}]
    r = client.post("/events", json=corps)
    assert r.status_code == 202
    assert r.content == b""
    assert len(store.events) == 1


def test_events_invalides_refuses():
    r = client.post("/events", json=[{"villager_id": "V-0001"}])
    assert r.status_code == 422
    assert store.events == []


def test_ruptures_gardent_la_plus_recente():
    r = client.post("/ruptures", json=[
        {"product_id": "FS-0012", "date": "2026-11-20"},
        {"product_id": "FS-0012", "date": "2026-11-25"},
    ])
    assert r.status_code == 202
    assert str(store.ruptures["FS-0012"]) == "2026-11-25"


def test_cold_start_route():
    r = client.get("/reco/cold-start", params={"k": 3})
    assert r.status_code == 200
    assert len(r.json()) == 3
