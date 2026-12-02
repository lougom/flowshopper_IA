import pandas as pd
import os
from fastapi import FastAPI, HTTPException, Query, Response

from paths import DATA_DIR
from src.models.popular import Model as PopularModel
from src.models.habitual import Model as HabitualModel
from src.models.buy_again import Model as BuyAgainModel
from src.models.similar import Model as SimilarModel
from src.models.hybrid import Model as HybridModel
from src.models.cold_start import Model as ColdStartModel
from src.events import Event, Rupture, store

app = FastAPI()
# Modèles créés une seule fois, partagés par toutes les routes
popular = PopularModel()
habitual = HabitualModel()
buy_again = BuyAgainModel()
similar = SimilarModel()
hybrid = HybridModel()
cold_start = ColdStartModel()

# Dates de modification déjà lues : [commandes, catalogue, préférences]
last_update = [None, None, None]
history = None
catalog = None


def update_data() -> None:
    # Permet de modifier les variables globales ci-dessus
    global last_update, history, catalog

    # Dates de modification actuelles des deux fichiers
    date_commandes = os.path.getmtime(DATA_DIR / "flowshopper_orders.csv")
    date_catalogue = os.path.getmtime(DATA_DIR / "flowshopper_catalog.csv")

    date_users = os.path.getmtime(DATA_DIR / "flowshopper_users.csv")

    # Aucun fichier n'a changé : on ne fait rien
    if [date_commandes, date_catalogue, date_users] == last_update:
        return

    # On relit les deux fichiers avant d'entraîner quoi que ce soit
    history = pd.read_csv(DATA_DIR / "flowshopper_orders.csv").rename(columns=str.strip)
    catalog = pd.read_csv(DATA_DIR / "flowshopper_catalog.csv").rename(columns=str.strip)

    users = pd.read_csv(DATA_DIR / "flowshopper_users.csv").rename(columns=str.strip)

    # Les modèles utilisent les deux fichiers : on les réentraîne ensemble
    popular.fit(history, catalog)
    habitual.fit(history, catalog)
    buy_again.fit(history, catalog)
    similar.fit(history, catalog)
    hybrid.fit(history, catalog)
    cold_start.fit(history, catalog, users)

    # On mémorise les nouvelles dates
    last_update = [date_commandes, date_catalogue, date_users]
    
# Initialisation des ( variables / modèles ) initiales 
update_data()

@app.get("/reco/popular")
def reco_popular(k: int = 10):
    update_data()
    return popular.recommend(villager_id=None, k=k)

@app.get("/reco/usual")
def reco_usual(villager_id : str | None = None , k: int = 100):
    update_data()
    return habitual.recommend(villager_id, k=k)

@app.get("/reco/buy-again")
def reco_buy_again(villager_id: str, k: int = Query(10, ge=1, le=50)):
    update_data()
    return buy_again.recommend(villager_id, k=k)

@app.get("/reco/similar")
def reco_similar(product_id: str, villager_id: str | None = None,
                 k: int = Query(10, ge=1, le=50)):
    update_data()
    if product_id not in similar.position:
        raise HTTPException(status_code=404, detail="Produit inconnu")
    return similar.recommend(villager_id, k=k, context={"product_id": product_id})

@app.get("/reco/for-you")
def reco_for_you(villager_id: str, k: int = Query(10, ge=1, le=50)):
    update_data()
    # Historique trop court : on répond avec le cold start
    if cold_start.est_nouveau(villager_id):
        return cold_start.recommend(villager_id, k=k)
    return hybrid.recommend(villager_id, k=k)

@app.get("/reco/cold-start")
def reco_cold_start(villager_id: str | None = None, k: int = Query(10, ge=1, le=50)):
    update_data()
    return cold_start.recommend(villager_id, k=k)

@app.post("/events", status_code=202)
def receive_events(events: list[Event]):
    # Mock : les événements sont gardés en mémoire (voir src/events.py)
    store.add_events(events)
    return Response(status_code=202)

@app.post("/ruptures", status_code=202)
def receive_ruptures(ruptures: list[Rupture]):
    # Mock : les ruptures de stock sont gardées en mémoire (voir src/events.py)
    store.add_ruptures(ruptures)
    return Response(status_code=202)

# @app.delete("/villagers/{id}")

