import pandas as pd
from fastapi import FastAPI

from paths import DATA_DIR
from src.models.popular import Model as PopularModel
from src.models.habitual import Model as HabitualModel

app = FastAPI()


# Chargé une seule fois, au démarrage du serveur
history = pd.read_csv(DATA_DIR / "flowshopper_orders.csv").rename(columns=str.strip)
catalog = pd.read_csv(DATA_DIR / "flowshopper_catalog.csv").rename(columns=str.strip) 
préférences_user = pd.read_csv(DATA_DIR / "flowshopper_users.csv").rename(columns=str.strip)  

popular = PopularModel()
popular.fit(history, catalog)

habitual = HabitualModel()
habitual.fit(history, catalog)


@app.get("/reco/popular")
def reco_popular(k: int = 10):
    return popular.recommend(villager_id=None, k=k)

@app.get("/reco/usual")
def reco_usual(villager_id : str | None = None , k: int = 10):
    return habitual.recommend(villager_id, k=k)

# @app.get("/reco/buy-again")
# @app.get("/reco/similar")
# @app.get("/reco/for-you")
# @app.post("/reco/events")
# @app.delete("/reco/villagers/{id}")

