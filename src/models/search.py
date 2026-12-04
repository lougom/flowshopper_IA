"""Réordonner les résultats d'une recherche pour un villageois (profil Resetti).

Règle simple : d'abord les produits qu'il achète le plus souvent, puis, à égalité,
les plus achetés sur l'île.
"""

import pandas as pd

from src.filters import filters
from src.interface import Suggestion


def reordonner(product_ids: list[str], villager_id: str | None, habitual, popular,
               allergenes: list[str] | None = None) -> list[Suggestion]:
    # Combien de dates d'achat pour ce villageois : {product_id: nombre}
    siens = habitual.per_user[habitual.per_user["user_id"] == str(villager_id)]
    habitudes = dict(zip(siens["product_id"], siens["dates"]))
    # Quantité achetée sur toute l'île : {product_id: total}
    ile = dict(zip(popular.ranking["product_id"], popular.ranking["total"]))

    # dict.fromkeys enlève les doublons en gardant l'ordre ; les produits inconnus sont ignorés
    connus = [pid for pid in dict.fromkeys(product_ids) if pid in ile]
    table = pd.DataFrame({
        "product_id": connus,
        "habitude": [int(habitudes.get(pid, 0)) for pid in connus],
        "ile": [int(ile[pid]) for pid in connus],
    })
    table = table.sort_values(["habitude", "ile"], ascending=False, kind="stable")

    # Jamais de produit à risque
    table = filters(table, villager_id, allergenes)

    total = len(table)
    return [
        {
            "product_id": row.product_id,
            # Score entre 0 et 1, qui ne sert qu'à garder l'ordre
            "score": round((total - rang) / total, 4),
            "reason": ("Vous l'achetez souvent" if row.habitude
                       else "Classé selon les achats de l'île"),
        }
        for rang, row in enumerate(table.itertuples())
    ]
