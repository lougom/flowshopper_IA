import os
from uuid import uuid4

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Response

from paths import DATA_DIR
from src.events import Disponibilite, Lot, Profil, Recherche, recevoir, store
from src.models.buy_again import Model as BuyAgainModel
from src.models.cold_start import Model as ColdStartModel
from src.models.habitual import Model as HabitualModel
from src.models.hybrid import Model as HybridModel
from src.models.popular import Model as PopularModel
from src.models.search import reordonner
from src.models.similar import Model as SimilarModel

app = FastAPI()


@app.middleware("http")
async def ajouter_request_id(request, call_next):
    # Chaque réponse de suggestions reçoit un identifiant unique, que le site recopie dans ses
    # événements. Il est dans un en-tête : le corps reste la liste de la section 5.
    reponse = await call_next(request)
    if request.url.path.startswith("/reco/"):
        reponse.headers["X-Request-Id"] = str(uuid4())
    return reponse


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
users = None


def update_data() -> None:
    # Permet de modifier les variables globales ci-dessus
    global last_update, history, catalog, users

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

def liste(texte: str | None) -> list[str] | None:
    # "milk,nuts" -> ["milk", "nuts"]
    return [m.strip() for m in texte.split(",") if m.strip()] if texte else None


# « appel » est une fonction donnée par la route : appel(10) demande 10 produits au modèle.
# Cela évite de recopier les mêmes vérifications dans chaque route.
def suggerer(route: str, appel, villager_id: str | None, k: int):
    """Appelle le modèle, retire les produits en rupture ou ignorés, puis coupe à k.

    appel(k) renvoie la liste du modèle. Quand il y a des produits à retirer, on demande
    le maximum (50) pour que la liste reste pleine après le retrait.
    """
    try:
        update_data()
        exclus = store.exclusions(villager_id, route)
        resultat = appel(max(k, 50) if exclus else k)
    except Exception:  # noqa: BLE001 - toute panne du modèle devient un 503
        raise HTTPException(status_code=503, detail="Modèle indisponible")
    # On garde les produits non exclus, puis les k premiers
    return [s for s in resultat if s["product_id"] not in exclus][:k]


def refuser_efface(villager_id: str) -> None:
    # Erreur explicite plutôt qu'une liste vide : le site sait pourquoi il n'y a rien
    if villager_id in store.effaces:
        raise HTTPException(status_code=404, detail="Villageois effacé")


@app.get("/reco/popular")
def reco_popular(k: int = Query(10, ge=1, le=50), villager_id: str | None = None,
                 allergens: str | None = None, diets: str | None = None):
    context = {"allergens": liste(allergens), "diets": liste(diets)}
    # lambda n: ... = petite fonction sans nom, que suggerer appellera avec le nombre voulu
    return suggerer("popular", lambda n: popular.recommend(villager_id, k=n, context=context),
                    villager_id, k)

@app.get("/reco/usual")
def reco_usual(villager_id: str, k: int = Query(10, ge=1, le=50),
               allergens: str | None = None):
    refuser_efface(villager_id)
    context = {"allergens": liste(allergens)}
    return suggerer("usual", lambda n: habitual.recommend(villager_id, k=n, context=context),
                    villager_id, k)

@app.get("/reco/buy-again")
def reco_buy_again(villager_id: str, k: int = Query(10, ge=1, le=50),
                   allergens: str | None = None):
    refuser_efface(villager_id)
    context = {"allergens": liste(allergens)}
    return suggerer("buy-again", lambda n: buy_again.recommend(villager_id, k=n, context=context),
                    villager_id, k)

@app.get("/reco/similar")
def reco_similar(product_id: str, villager_id: str | None = None,
                 k: int = Query(10, ge=1, le=50), allergens: str | None = None):
    try:
        update_data()
        connu = product_id in similar.position
    except Exception:  # noqa: BLE001 - toute panne du modèle devient un 503
        raise HTTPException(status_code=503, detail="Modèle indisponible")
    if not connu:
        raise HTTPException(status_code=404, detail="Produit inconnu")
    context = {"product_id": product_id, "allergens": liste(allergens)}
    return suggerer("similar", lambda n: similar.recommend(villager_id, k=n, context=context),
                    villager_id, k)

@app.get("/reco/for-you")
def reco_for_you(villager_id: str, k: int = Query(10, ge=1, le=50),
                 allergens: str | None = None, diets: str | None = None):
    context = {"allergens": liste(allergens), "diets": liste(diets)}

    def appel(n):
        # Historique trop court, ou villageois effacé : on répond avec le cold start
        if cold_start.est_nouveau(villager_id):
            return cold_start.recommend(villager_id, k=n, context=context)
        return hybrid.recommend(villager_id, k=n, context=context)

    return suggerer("for-you", appel, villager_id, k)

@app.get("/reco/cold-start")
def reco_cold_start(villager_id: str | None = None, k: int = Query(10, ge=1, le=50),
                    allergens: str | None = None, diets: str | None = None):
    context = {"allergens": liste(allergens), "diets": liste(diets)}
    return suggerer("cold-start", lambda n: cold_start.recommend(villager_id, k=n, context=context),
                    villager_id, k)


@app.post("/reco/search-reorder")
def reco_search_reorder(recherche: Recherche, allergens: str | None = None):
    villager_id = recherche.villagerId
    # Un villageois effacé n'a plus d'historique : il est traité comme un visiteur
    if villager_id in store.effaces:
        villager_id = None
    # Pas de suggerer() ici : on réordonne, on ne retire et on ne coupe rien
    try:
        update_data()
        return reordonner(recherche.productIds, villager_id, habitual, liste(allergens))
    except Exception:  # noqa: BLE001 - toute panne du modèle devient un 503
        raise HTTPException(status_code=503, detail="Modèle indisponible")


# --- Ce que le site envoie à la reco (contrat, sections 4 et 6) ---

@app.post("/events", status_code=202)
def receive_events(lot: Lot):
    update_data()
    return recevoir(lot.events, set(catalog["id"]), set(users["user_id"].astype(str)))

@app.put("/villagers/{villager_id}", status_code=204)
def put_villager(villager_id: str, profil: Profil):
    # Le PUT remplace tout le profil : le renvoyer deux fois ne change rien
    store.set_profil(villager_id, profil)
    return Response(status_code=204)

@app.delete("/villagers/{villager_id}/profile", status_code=204)
def delete_profile(villager_id: str):
    # Consentement retiré : préférences et événements oubliés, identifiant toujours valide
    store.retirer_profil(villager_id)
    return Response(status_code=204)

@app.delete("/villagers/{villager_id}", status_code=204)
def delete_villager(villager_id: str):
    # Effacement RGPD ; un identifiant inconnu ou déjà effacé est aussi un succès
    store.effacer(villager_id)
    return Response(status_code=204)

@app.put("/products/{product_id}/availability", status_code=204)
def put_availability(product_id: str, dispo: Disponibilite):
    update_data()
    if product_id not in set(catalog["id"]):
        raise HTTPException(status_code=404, detail="Produit inconnu")
    store.set_disponibilite(product_id, dispo)
    return Response(status_code=204)
