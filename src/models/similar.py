"""Modèle « Similar products » : les produits proches d'un produit donné.

Basé uniquement sur le contenu du catalogue : texte (nom et description),
rayon, valeurs nutritionnelles et prix. L'historique n'est pas utilisé.
"""

import re

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.filters import filters
from src.interface import Suggestion

# Poids de chaque critère dans le score final (total = 1)
POIDS = {"nom": 0.35, "description": 0.20, "rayon": 0.20, "nutrition": 0.15, "prix": 0.10}

NUTRITION = [
    "energy_kcal", "fat_g", "saturated_fat_g", "sugars_g", "salt_g", "protein_g", "fiber_g",
]

# Façon d'écrire la base du prix dans les raisons
BASES = {"per kg": "au kilo", "per L": "au litre", "per piece": "à la pièce"}

# Taille écrite à la fin du nom : "400 g", "1.5 L", "pack of 4", "1 piece"
TAILLE_FIN = re.compile(r"\s+(pack of \d+|\d+(\.\d+)? (g|kg|ml|cl|L|m|pieces?))$")
# Taille écrite ailleurs : "6-pack", "size M", "30 L trash bags"
TAILLE_AUTRE = re.compile(r"\s+(\d+-pack|size \w+|\d+(\.\d+)? (L|m)(?=\s|$))")


def sans_taille(nom: str) -> str:
    # Deux produits avec le même résultat sont le même produit en tailles différentes
    return TAILLE_AUTRE.sub("", TAILLE_FIN.sub("", nom)).strip().lower()


def similarite_texte(textes: list[str]) -> np.ndarray:
    # TF-IDF : un mot rare pèse plus qu'un mot présent partout
    matrice = TfidfVectorizer(
        stop_words="english", ngram_range=(1, 2), sublinear_tf=True
    ).fit_transform(textes)
    return cosine_similarity(matrice)


def similarite_nutrition(catalog: pd.DataFrame) -> np.ndarray:
    valeurs = catalog.reindex(columns=NUTRITION).astype(float)
    # Même échelle pour toutes les colonnes
    ecart_type = valeurs.std().replace(0, 1).fillna(1)
    # (valeur - moyenne) / écart type : les calories ne pèsent pas plus que le sel
    normalisees = ((valeurs - valeurs.mean()) / ecart_type).to_numpy()

    resultat = np.zeros((len(catalog), len(catalog)))
    for i in range(len(catalog)):
        ecarts = np.abs(normalisees - normalisees[i])
        # Nombre de valeurs renseignées chez les deux produits
        communes = (~np.isnan(ecarts)).sum(axis=1)
        ecart_moyen = np.nansum(ecarts, axis=1) / np.maximum(communes, 1)
        # Aucune valeur commune (produit non alimentaire) : similarité nulle
        # exp(-écart) : écart nul -> 1 (identiques), grand écart -> proche de 0
        resultat[i] = np.where(communes > 0, np.exp(-ecart_moyen), 0.0)
    return resultat


def similarite_prix(catalog: pd.DataFrame) -> np.ndarray:
    prix = catalog["unit_price_bells"].astype(float).to_numpy()
    base = catalog["unit_price_basis"].to_numpy()
    # Rapport entre le plus petit et le plus grand : 1 = même prix
    # outer compare chaque prix avec tous les autres et donne un tableau carré
    rapport = np.minimum.outer(prix, prix) / np.maximum.outer(prix, prix)
    # On ne compare jamais un prix au kilo avec un prix à la pièce
    return np.where(base[:, None] == base[None, :], rapport, 0.0)


class Model:
    name = "similar"

    def __init__(self):
        self.catalog = pd.DataFrame()
        self.position = {}     # product_id -> numéro de ligne
        self.parties = {}      # une matrice de similarité par critère
        self.similarity = None # matrice du score final

    def fit(self, history: pd.DataFrame, catalog: pd.DataFrame) -> None:
        self.catalog = catalog.reset_index(drop=True)
        self.position = {pid: i for i, pid in enumerate(self.catalog["id"])}
        self.catalog["cle"] = self.catalog["name"].apply(sans_taille)

        # La marque est retirée du texte : on compare les produits, pas les marques
        noms, descriptions = [], []
        for _, row in self.catalog.iterrows():
            marque = str(row["brand"]).lower()
            noms.append(row["cle"].replace(marque, " "))
            descriptions.append(str(row["description"]).lower().replace(marque, " "))

        rayons = self.catalog["subcategory"].to_numpy()
        self.parties = {
            "nom": similarite_texte(noms),
            "description": similarite_texte(descriptions),
            "rayon": (rayons[:, None] == rayons[None, :]).astype(float),
            "nutrition": similarite_nutrition(self.catalog),
            "prix": similarite_prix(self.catalog),
        }
        self.similarity = sum(POIDS[nom] * partie for nom, partie in self.parties.items())

    def _raison(self, i: int, j: int) -> str:
        source = self.catalog.iloc[i]
        autre = self.catalog.iloc[j]

        # Points communs
        communs = []
        if autre["subcategory"] == source["subcategory"]:
            communs.append(f"même rayon ({source['subcategory']})")
        else:
            communs.append(f"même catégorie ({source['category']})")
        if self.parties["nom"][i, j] >= 0.3:
            communs.append("nom voisin")
        if self.parties["nutrition"][i, j] >= 0.7:
            communs.append("valeurs nutritionnelles proches")

        # Différences
        differences = []
        if autre["brand"] != source["brand"]:
            differences.append("autre marque")
        if autre["unit_price_basis"] == source["unit_price_basis"]:
            rapport = autre["unit_price_bells"] / source["unit_price_bells"]
            base = BASES.get(source["unit_price_basis"], "")
            if rapport >= 1.15:
                differences.append(f"plus cher {base}".strip())
            elif rapport <= 0.85:
                differences.append(f"moins cher {base}".strip())
        # Sucres pour 100 g : on signale seulement un écart net
        ecart_sucre = autre.get("sugars_g", np.nan) - source.get("sugars_g", np.nan)
        if ecart_sucre >= 5:
            differences.append("plus sucré")
        elif ecart_sucre <= -5:
            differences.append("moins sucré")

        raison = f"Proche de {source['name']} : {', '.join(communs)}"
        if differences:
            raison += f" ; différence : {', '.join(differences)}"
        return raison

    def recommend(self, villager_id: str | None = None, k: int = 10,
                  context: dict | None = None) -> list[Suggestion]:
        product_id = (context or {}).get("product_id")
        if product_id not in self.position:
            return []
        i = self.position[product_id]
        source = self.catalog.iloc[i]

        table = pd.DataFrame({
            "product_id": self.catalog["id"],
            "cle": self.catalog["cle"],
            "category": self.catalog["category"],
            "ligne": range(len(self.catalog)),
            "score": self.similarity[i],
        })
        # Même catégorie uniquement, sans le produit lui-même ni ses autres tailles
        table = table[
            (table["category"] == source["category"])
            & (table["cle"] != source["cle"])
        ].sort_values("score", ascending=False)

        allergenes = (context or {}).get("allergens")
        if (villager_id is not None or allergenes) and not table.empty:
            table = filters(table, villager_id, allergenes)

        # Un autre produit n'apparaît qu'une fois, même s'il existe en plusieurs tailles
        top = table.drop_duplicates("cle").head(k)

        return [
            {
                "product_id": row.product_id,
                "score": round(float(row.score), 4),
                "reason": self._raison(i, row.ligne),
            }
            for row in top.itertuples()
        ]
