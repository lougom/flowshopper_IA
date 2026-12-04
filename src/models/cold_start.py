"""Modèle « Cold start » : le villageois est nouveau, on n'a presque rien sur lui.

On part du classement des produits populaires, puis on tient compte de ce que
le villageois a déclaré à l'inscription :
- régime (vegan, végétarien, sans gluten) : les produits alimentaires qui ne
  portent pas le label correspondant sont retirés ;
- catégories préférées : leurs produits passent devant ;
- allergènes : filtre commun (src/filters.py).
"""

import pandas as pd

from src.events import store
from src.filters import decouper_liste, filters, filtrer_regimes, regimes_declares
from src.interface import Suggestion

# En dessous de ce nombre de commandes, le villageois est traité en cold start.
# Courbe « historique masqué » (scripts/evaluer_modeles.py) : dès 1 commande, l'hybride
# fait mieux (NDCG@10 0,63 contre 0,19), donc un seul achat suffit.
SEUIL_COMMANDES = 1

# Multiplicateur de score pour les produits d'une catégorie préférée
BONUS_CATEGORIE = 3.0


class Model:
    name = "cold_start"

    def __init__(self):
        self.ranking = pd.DataFrame()   # product_id, total, name, subcategory, labels
        self.preferences = pd.DataFrame()
        self.nb_commandes = {}          # villageois -> nombre de commandes connues

    def fit(self, history: pd.DataFrame, catalog: pd.DataFrame,
            preferences: pd.DataFrame | None = None) -> None:
        # Classement de l'île, avec ce qu'il faut du catalogue pour les régimes et les catégories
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

        # Nombre de commandes par villageois (par date si le fichier n'a pas d'order_id)
        colonne_commande = "order_id" if "order_id" in history.columns else "order_date"
        self.nb_commandes = (
            history.assign(user_id=history["user_id"].astype(str))
            .groupby("user_id")[colonne_commande].nunique()
            .to_dict()
        )

    def est_nouveau(self, villager_id: str | None) -> bool:
        """Vrai si le villageois a trop peu de commandes pour un modèle personnalisé."""
        # Effacé : la reco ne se sert plus de son historique
        if villager_id is None or str(villager_id) in store.effaces:
            return True
        return self.nb_commandes.get(str(villager_id), 0) < SEUIL_COMMANDES

    def _categories_preferees(self, villager_id) -> list[str]:
        # Profil reçu de l'API en priorité, sinon CSV ; rien pour un villageois effacé
        if villager_id is None or str(villager_id) in store.effaces:
            return []
        profil = store.profils.get(str(villager_id))
        if profil is not None:
            return list(profil.favoriteCategories)

        lignes = self.preferences[self.preferences["user_id"] == str(villager_id)]
        if lignes.empty:
            return []
        return decouper_liste(lignes.iloc[0].get("favorite_categories"))

    def recommend(self, villager_id: str | None, k: int = 10,
                  context: dict | None = None) -> list[Suggestion]:
        context = context or {}
        if self.ranking.empty:
            return []

        # 1. Régime : on retire ce qui ne convient pas
        table = filtrer_regimes(self.ranking, regimes_declares(villager_id, context.get("diets")))

        # 2. Score = quantité achetée sur l'île, multipliée pour les catégories préférées
        table = table.assign(
            preferee=table["subcategory"].isin(self._categories_preferees(villager_id))
        )
        # map remplace vrai par le bonus et faux par 1, puis on multiplie ligne par ligne
        table["score"] = table["total"] * table["preferee"].map({True: BONUS_CATEGORIE, False: 1.0})
        table = table.sort_values("score", ascending=False)

        # 3. Allergènes, avant de couper à k (sans_filtre : pour l'évaluation seulement)
        if not context.get("sans_filtre"):
            table = filters(table, villager_id, context.get("allergens"))

        return [self._suggestion(row) for row in table.head(k).itertuples()]

    @staticmethod
    def _suggestion(row) -> Suggestion:
        if row.preferee:
            raison = (f"Nouveau sur l'île : populaire dans vos catégories préférées "
                      f"({row.subcategory}) : {row.name}")
        else:
            raison = f"Nouveau sur l'île : parmi les plus achetés : {row.name}"
        return {
            "product_id": row.product_id,
            "score": round(float(row.score), 2),
            "reason": raison,
        }
