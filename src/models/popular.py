"""Modèle « Populaire » : les produits les plus achetés sur l'île.

Aucun apprentissage : fit compte les achats, recommend lit le classement.
"""

import pandas as pd

from src.filters import filters, filtrer_regimes, regimes_declares
from src.interface import Suggestion


class Model:
    name = "popular"

    def __init__(self):
        self.ranking = pd.DataFrame()  # sera rempli par fit

    def fit(self, history: pd.DataFrame, catalog: pd.DataFrame) -> None:
        # 1. Total acheté par produit, du plus grand au plus petit
        totals = (
            history.groupby("product_id")["quantity"]
            .sum()
            .sort_values(ascending=False)
            .reset_index(name="total")
        )

        # 2. Ajouter le nom du produit (merge avec le catalogue)
        # labels et category (si présents) servent au filtre de régime
        colonnes = [c for c in ["id", "name", "labels", "category"] if c in catalog.columns]
        self.ranking = totals.merge(
            catalog[colonnes],
            left_on="product_id",
            right_on="id",
            how="left",
        )

    def recommend(self, villager_id: str | None, k: int = 10,
                  context: dict | None = None) -> list[Suggestion]:
        # Même classement pour tout le monde, mais les allergènes et régimes déclarés
        # (par le villageois, ou passés dans context) sont retirés avant de couper à k.
        context = context or {}
        top = filters(self.ranking, villager_id, context.get("allergens"))

        top = filtrer_regimes(top, regimes_declares(villager_id, context.get("diets")))

        return [
            {
                "product_id": row.product_id,
                "score": int(row.total),
                "reason": f"Parmi les plus achetés sur l'île : {row.name}",
            }
            for row in top.head(k).itertuples()
        ]
