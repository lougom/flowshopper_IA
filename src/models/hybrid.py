"""Modèle « Recommended for you » : mélange de quatre signaux.

- habitude : ce que le villageois achète déjà, les commandes récentes comptant plus
- collaboratif : kNN item-item, produits achetés par les mêmes villageois
- contenu : produits proches de ceux qu'il achète (modèle « similar »)
- populaire : produits achetés par le plus de villageois

En validation (scripts/evaluer_modeles.py), le meilleur NDCG donne presque tout à
l'habitude. On garde un peu de collaboratif et de contenu pour proposer aussi des
produits proches, pour une perte très faible (0.810 contre 0.816).
"""

import numpy as np
import pandas as pd
from sklearn.metrics.pairwise import cosine_similarity

from src.filters import filters
from src.interface import Suggestion
from src.models.similar import Model as SimilarModel

POIDS = {"habitude": 0.70, "collaboratif": 0.10, "contenu": 0.05, "populaire": 0.15}

# Nombre de voisins gardés par produit (kNN)
VOISINS = 30

# Une commande compte 0.9 fois autant que la commande qui la suit
OUBLI = 0.9


def normaliser(scores: np.ndarray) -> np.ndarray:
    # Ramène le plus grand score à 1, pour pouvoir additionner les signaux
    maximum = scores.max() if scores.size else 0
    return scores / maximum if maximum > 0 else scores


class Model:
    name = "hybrid"

    def __init__(self):
        self.poids = dict(POIDS)
        self.similar = SimilarModel()
        self.produits = np.array([])  # identifiants, dans l'ordre des colonnes
        self.noms = {}                # product_id -> nom
        self.users = {}               # villageois -> numéro de ligne
        self.achats = None            # matrice villageois x produit (nombre de dates)
        self.habitudes = None         # matrice villageois x produit (part pondérée)
        self.voisins = None           # similarité item-item, réduite aux voisins
        self.contenu = None           # similarité de contenu entre produits
        self.populaire = None         # part des villageois ayant acheté chaque produit

    def fit(self, history: pd.DataFrame, catalog: pd.DataFrame) -> None:
        history = history.copy()
        history["user_id"] = history["user_id"].astype(str)

        self.produits = catalog["id"].to_numpy()
        self.noms = dict(zip(catalog["id"], catalog["name"]))
        colonnes = {pid: j for j, pid in enumerate(self.produits)}
        self.users = {uid: i for i, uid in enumerate(sorted(history["user_id"].unique()))}

        # Un achat = (villageois, produit, date), limité aux produits du catalogue
        achats = history[["user_id", "product_id", "order_date"]].drop_duplicates()
        achats = achats[achats["product_id"].isin(colonnes)]

        # Poids de chaque commande : la plus récente vaut 1, les plus anciennes de moins en moins
        commandes = (
            achats[["user_id", "order_date"]]
            .drop_duplicates()
            .sort_values(["user_id", "order_date"])
        )
        # rang 0 = commande la plus récente, 1 = la précédente, etc. (poids 1, 0.9, 0.81...)
        rang = commandes.groupby("user_id").cumcount(ascending=False)
        commandes["poids"] = OUBLI ** rang
        total = commandes.groupby("user_id")["poids"].sum()
        achats = achats.merge(commandes, on=["user_id", "order_date"])

        lignes = achats["user_id"].map(self.users).to_numpy()
        cols = achats["product_id"].map(colonnes).to_numpy()
        forme = (len(self.users), len(self.produits))

        # Grand tableau : une ligne par villageois, une colonne par produit.
        # np.add.at ajoute 1 dans la bonne case pour chaque achat, même répété.
        self.achats = np.zeros(forme)
        np.add.at(self.achats, (lignes, cols), 1)
        self.habitudes = np.zeros(forme)
        np.add.at(
            self.habitudes,
            (lignes, cols),
            (achats["poids"] / achats["user_id"].map(total)).to_numpy(),
        )

        # Collaboratif : deux produits sont proches s'ils ont les mêmes acheteurs.
        # Le log évite qu'un villageois très fidèle écrase les autres.
        # .T retourne le tableau (produits en lignes) pour comparer les produits entre eux
        item_item = cosine_similarity(np.log1p(self.achats).T)
        np.fill_diagonal(item_item, 0)
        # Pour chaque produit, on ne garde que les voisins les plus proches
        if len(self.produits) > VOISINS:
            # limite = pour chaque produit, le score de son 30e voisin ; en dessous on met 0
            limite = np.sort(item_item, axis=1)[:, -VOISINS]
            item_item = np.where(item_item >= limite[:, None], item_item, 0)
        self.voisins = item_item

        # Contenu : on réutilise « similar », réaligné sur l'ordre du catalogue
        self.similar.fit(history, catalog)
        self.contenu = self.similar.similarity.copy()
        np.fill_diagonal(self.contenu, 0)

        self.populaire = (self.achats > 0).sum(axis=0) / max(len(self.users), 1)

    def signaux(self, villager_id: str) -> dict:
        """Les quatre scores (entre 0 et 1) de chaque produit pour un villageois."""
        zeros = np.zeros(len(self.produits))
        i = self.users.get(str(villager_id))
        if i is None:
            # Villageois sans historique : seule la popularité est disponible
            return {
                "habitude": zeros, "collaboratif": zeros, "contenu": zeros,
                "populaire": normaliser(self.populaire),
            }
        profil = np.log1p(self.achats[i])
        return {
            "habitude": normaliser(self.habitudes[i]),
            # @ = produit matriciel : un produit marque des points s'il est proche de ceux achetés
            "collaboratif": normaliser(self.voisins @ profil),
            "contenu": normaliser(self.contenu @ profil),
            "populaire": normaliser(self.populaire),
        }

    def _raison(self, villager_id: str, j: int, apports: dict) -> str:
        # La raison suit le signal qui a le plus contribué au score
        principal = max(apports, key=lambda signal: apports[signal][j])
        nom = self.noms[self.produits[j]]
        i = self.users.get(str(villager_id))

        if principal == "habitude":
            return f"Vous l'achetez souvent ({int(self.achats[i, j])} fois) : {nom}"
        if principal in ("collaboratif", "contenu"):
            # Le produit déjà acheté qui explique le mieux cette suggestion
            matrice = self.voisins if principal == "collaboratif" else self.contenu
            # argmax (ligne suivante) donne la position du plus grand lien
            liens = matrice[j] * np.log1p(self.achats[i])
            reference = self.noms[self.produits[int(np.argmax(liens))]]
            if principal == "collaboratif":
                return f"Souvent pris par les villageois qui achètent {reference} : {nom}"
            return f"Proche de {reference} que vous achetez : {nom}"
        return f"Parmi les plus achetés sur l'île : {nom}"

    def recommend(self, villager_id: str, k: int = 10,
                  context: dict | None = None) -> list[Suggestion]:
        apports = {
            signal: self.poids[signal] * valeurs
            for signal, valeurs in self.signaux(villager_id).items()
        }
        score = sum(apports.values())

        table = pd.DataFrame({
            "product_id": self.produits,
            "ligne": range(len(self.produits)),
            "score": score,
        })
        table = table[table["score"] > 0].sort_values("score", ascending=False)
        if table.empty:
            return []

        # Filtre allergènes avant de couper à k
        table = filters(table, villager_id, (context or {}).get("allergens"))

        return [
            {
                "product_id": row.product_id,
                "score": round(float(row.score), 4),
                "reason": self._raison(villager_id, row.ligne, apports),
            }
            for row in table.head(k).itertuples()
        ]
