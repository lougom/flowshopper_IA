import pytest

from src.events import store


@pytest.fixture(autouse=True)
def fichier_temporaire(tmp_path, monkeypatch):
    # Les tests n'écrivent jamais dans le vrai fichier des villageois effacés
    monkeypatch.setattr(store, "fichier", tmp_path / "effaces.json")
    store.clear()
    yield
    store.clear()
