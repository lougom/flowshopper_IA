import os
import random
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

import paths
from src.events import store


def fabriquer_donnees(dossier: Path) -> None:
    """Écrit trois petits CSV inventés, avec les mêmes colonnes que les vrais."""
    hasard = random.Random(0)   # toujours les mêmes données d'un lancement à l'autre
    produits = [f"FS-{i:04d}" for i in range(1, 91)]

    pd.DataFrame([{
        "id": pid, "name": f"Test produit {i} 1 kg", "brand": "Test",
        "category": "Food", "subcategory": ["Bakery", "Dairy & Eggs"][i % 2],
        "description": f"Test product number {i}",
        "unit_price_bells": 100 + i, "unit_price_basis": "per kg", "labels": "vegan",
        # Un tiers au lait, un tiers au céleri, un tiers inconnu (case vide)
        "allergens": ["milk", "celery", ""][i % 3],
        "energy_kcal": 100 + i, "fat_g": 1, "saturated_fat_g": 1, "sugars_g": i % 20,
        "salt_g": 1, "protein_g": 1, "fiber_g": 1,
    } for i, pid in enumerate(produits)]).to_csv(dossier / "flowshopper_catalog.csv", index=False)

    commandes = []
    for v in range(1, 31):
        habituels = hasard.sample(produits, 8)   # les produits préférés de ce villageois
        for n in range(8):                       # une commande par semaine
            jour = date(2026, 10, 3) + timedelta(weeks=n)
            for pid in hasard.sample(habituels, 5) + hasard.sample(produits, 8):
                commandes.append({
                    "order_id": f"O-{v}-{n}", "user_id": f"V-{v:04d}", "order_number": n + 1,
                    "order_date": jour.isoformat(), "product_id": pid, "quantity": 1,
                })
    pd.DataFrame(commandes).to_csv(dossier / "flowshopper_orders.csv", index=False)

    pd.DataFrame([{
        "user_id": f"V-{v:04d}", "declared_diets": "", "declared_allergens": "",
        "favorite_categories": "",
    } for v in range(1, 31)]).to_csv(dossier / "flowshopper_users.csv", index=False)


# Sur GitHub il n'y a pas de dossier data/ : on en fabrique un faux.
# Ce bloc s'exécute avant l'import des fichiers de test, donc avant l'API.
if (os.environ.get("RECO_FAKE_DATA")
        or not (paths.DATA_DIR / "flowshopper_orders.csv").exists()):
    paths.DATA_DIR = Path(tempfile.mkdtemp())
    fabriquer_donnees(paths.DATA_DIR)


@pytest.fixture(autouse=True)
def fichier_temporaire(tmp_path, monkeypatch):
    # Les tests n'écrivent jamais dans le vrai fichier des villageois effacés
    monkeypatch.setattr(store, "fichier", tmp_path / "effaces.json")
    store.clear()
    yield
    store.clear()
