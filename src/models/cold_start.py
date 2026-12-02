"""Modèle « Cold start » : le villageois est nouveau, on n'a presque rien sur lui.

On part du classement des produits populaires, puis on tient compte de ce que
le villageois a déclaré à l'inscription :
- régime (vegan, végétarien, sans gluten) : les produits alimentaires qui ne
  portent pas le label correspondant sont retirés ;
- catégories préférées : leurs produits passent devant ;
- allergènes : filtre commun (src/filters.py).
"""

import pandas as pd

from src.filters import filters
from src.interface import Suggestion

# En dessous de ce nombre de commandes, le villageois est traité en cold start
SEUIL_COMMANDES = 3

# Multiplicateur de score pour les produits d'une catégorie préférée
BONUS_CATEGORIE = 3.0

SEPARATEUR = "|"

# Régime déclaré -> labels acceptés dans le catalogue ("vegan" convient aussi à "vegetarian")
REGIMES = {
    "vegan": {"vegan"},
    "vegetarian": {"vegan", "vegetarian"},
    "gluten_free": {"gluten_free"},
}


def couper(texte) -> list[str]:
    # "a|b" -> ["a", "b"] ; case vide -> []
    if pd.isna(texte):
        return []
    return [m.strip() for m in str(texte).split(SEPARATEUR) if m.strip()]


class Model:
    name = "cold_start"

    def __init__(self):
        self.ranking = pd.DataFrame()   # product_id, total, name, subcategory, labels
        self.preferences = pd.DataFrame()
        self.nb_commandes = {}          # villageois -> nombre de commandes connues

    def fit(self, history: pd.DataFrame, catalog: pd.DataFrame,
            preferences: pd.DataFrame | None = None) -> None:
        totals = history.groupby("product_id")["quantity"].sum().reset_index(name="total")
        infos = catalog[["id", "name", "subcategory", "labels", "category"]]
        self.ranking = (
            totals.merge(infos, left_on="product_id", right_on="id", how="inner")
            .drop(columns="id")
            .sort_values("total", ascending=False)
            .reset_index(drop=True)
        )

        # Préférences déclarées (users.csv) ; sans elles, le modèle reste « populaire »
        if preferences is None:
            preferences = pd.DataFrame(columns=["user_id"])
        self.preferences = preferences.assign(user_id=preferences["user_id"].astype(str))

        self.nb_commandes = (
            history.assign(user_id=history["user_id"].astype(str))
            .groupby("user_id")["order_id"].nunique().to_dict()
            if "order_id" in history.columns
            else history.assign(user_id=history["user_id"].astype(str))
            .groupby("user_id")["order_date"].nunique().to_dict()
        )

    def est_nouveau(self, villager_id: str | None) -> bool:
        """Vrai si le villageois a trop peu de commandes pour un modèle personnalisé."""
        if villager_id is None:
            return True
        return self.nb_commandes.get(str(villager_id), 0) < SEUIL_COMMANDES

    def _declarations(self, villager_id) -> tuple[list[str], list[str]]:
        # Régimes et catégories préférées déclarés par ce villageois
        if villager_id is None or self.preferences.empty:
            return [], []
        lignes = self.preferences[self.preferences["user_id"] == str(villager_id)]
        if lignes.empty:
            return [], []
        ligne = lignes.iloc[0]
        return (
            couper(ligne.get("declared_diets")),
            couper(ligne.get("favorite_categories")),
        )

    @staticmethod
    def _respecte_regime(row, regimes: list[str]) -> bool:
        # Le régime ne s'applique qu'à l'alimentaire (les autres produits n'ont pas de label de régime)
        if row.category != "Food":
            return True
        labels = set(couper(row.labels))
        return all(labels & REGIMES.get(r, set()) for r in regimes)

    def recommend(self, villager_id: str | None, k: int = 10,
                  context: dict | None = None) -> list[Suggestion]:
        regimes, favorites = self._declarations(villager_id)

        table = self.ranking.copy()
        if table.empty:
            return []

        if regimes:
            garde = [self._respecte_regime(r, regimes) for r in table.itertuples()]
            table = table[garde]

        # Score = quantité achetée sur l'île, multipliée pour les catégories préférées
        table["preferee"] = table["subcategory"].isin(favorites)
        table["score"] = table["total"] * table["preferee"].map({True: BONUS_CATEGORIE, False: 1.0})
        table = table.sort_values("score", ascending=False)

        # Filtre allergènes avant de couper à k (context={"sans_filtre": True} pour l'évaluation)
        if villager_id is not None and not (context or {}).get("sans_filtre"):
            table = filters(table, villager_id)

        suggestions = []
        for row in table.head(k).itertuples():
            if row.preferee:
                raison = f"Nouveau sur l'île : populaire dans vos catégories préférées ({row.subcategory}) : {row.name}"
            else:
                raison = f"Nouveau sur l'île : parmi les plus achetés : {row.name}"
            suggestions.append({
                "product_id": row.product_id,
                "score": round(float(row.score), 2),
                "reason": raison,
            })
        return suggestions
