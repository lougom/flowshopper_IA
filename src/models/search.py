"""Réordonner les résultats d'une recherche pour un villageois (profil Resetti).

La reco change l'ordre, jamais le contenu (contrat, section 5) : aucun produit n'est
ajouté ni retiré. Les produits que le villageois achète le plus passent devant ;
à égalité, et pour les produits jamais achetés, l'ordre reçu est conservé.
Un produit à risque (allergène déclaré ou inconnu) n'est pas retiré, mais passe à la fin.
"""

from src.filters import allergenes_declares, est_a_risque
from src.interface import Suggestion


def reordonner(product_ids: list[str], villager_id: str | None, habitual,
               allergenes: list[str] | None = None) -> list[Suggestion]:
    # dict.fromkeys enlève les doublons en gardant l'ordre reçu
    produits = list(dict.fromkeys(product_ids))
    habitudes, total_dates, a_risque = {}, 0, set()

    # Sans villageois (visiteur sans compte), l'ordre reçu est rendu tel quel
    if villager_id is not None:
        vid = str(villager_id)
        siens = habitual.per_user[habitual.per_user["user_id"] == vid]
        habitudes = dict(zip(siens["product_id"], siens["dates"]))
        total_dates = habitual.dates_per_user.get(vid, 0)
        declares = allergenes_declares(vid, allergenes)
        if declares:
            a_risque = {pid for pid in produits if est_a_risque(pid, declares)}

    # sorted garde l'ordre reçu entre deux produits de même clé
    classes = sorted(produits, key=lambda pid: (pid in a_risque, -int(habitudes.get(pid, 0))))

    def raison(pid: str) -> str:
        if pid in a_risque:
            return "Allergène déclaré ou inconnu : placé en fin de liste"
        if habitudes.get(pid, 0):
            return f"Acheté à {int(habitudes[pid])} dates sur vos {total_dates}"
        return "Ordre de la recherche"

    return [
        # Score entre 0 et 1, qui ne sert qu'à garder l'ordre
        {"product_id": pid, "score": round((len(classes) - rang) / len(classes), 4),
         "reason": raison(pid)}
        for rang, pid in enumerate(classes)
    ]
