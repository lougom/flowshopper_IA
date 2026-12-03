"""Évaluation de « Buy it again » et « Recommended for you ».

Découpage temporel : les modèles ne voient que les commandes d'avant la coupure,
et on regarde la première commande de chaque villageois après la coupure.

Il trace aussi la courbe « historique masqué » : on simule de nouveaux villageois en ne
gardant que leurs N dernières commandes avant la coupure, les autres villageois gardant
tout leur historique, et on regarde comment la qualité évolue
(resultats/courbe_historique.png et .csv).

Lancement, depuis la racine du repo :
    uv run python -m scripts.evaluer_modeles
"""

import itertools
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.decomposition import TruncatedSVD
from sklearn.metrics import (
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
)

from paths import DATA_DIR
from src.models.buy_again import (
    FEATURES,
    FENETRE,
    choisir_seuil,
    jeu_de_donnees,
    preparer,
)
from src.models.buy_again import Model as BuyAgain
from src.models.cold_start import Model as ColdStart
from src.models.habitual import Model as Habitual
from src.models.hybrid import Model as Hybrid
from src.models.hybrid import normaliser
from src.models.popular import Model as Popular

K = 10

# Nombres de commandes gardées par villageois pour la courbe (None = tout l'historique)
HISTORIQUES = [0, 1, 2, 3, 5, 8, 12, 20, None]
# Les villageois testés sont répartis en groupes, chacun joue à son tour les « nouveaux »
GROUPES = 5
SORTIE = Path(__file__).resolve().parents[1] / "resultats"


def paniers_suivants(history: pd.DataFrame, debut, fin) -> dict:
    # Première commande de chaque villageois entre « debut » et « fin »
    futur = history[(history["order_date"] >= debut) & (history["order_date"] < fin)]
    premiere = futur.groupby("user_id")["order_date"].transform("min")
    return futur[futur["order_date"] == premiere].groupby("user_id")["product_id"].agg(set).to_dict()


def mesurer(listes: dict, paniers: dict) -> dict:
    """Precision@K, Recall@K et NDCG@K, moyennés sur les villageois."""
    precisions, rappels, ndcgs = [], [], []
    for uid, panier in paniers.items():
        touches = [1 if pid in panier else 0 for pid in listes.get(uid, [])[:K]]
        precisions.append(sum(touches) / K)
        rappels.append(sum(touches) / len(panier))
        dcg = sum(t / np.log2(r + 2) for r, t in enumerate(touches))
        ideal = sum(1 / np.log2(r + 2) for r in range(min(len(panier), K)))
        ndcgs.append(dcg / ideal)
    return {
        f"Precision@{K}": np.mean(precisions),
        f"Recall@{K}": np.mean(rappels),
        f"NDCG@{K}": np.mean(ndcgs),
    }


def top_k(table: pd.DataFrame, colonne: str) -> dict:
    triee = table.sort_values(colonne, ascending=False)
    return triee.groupby("user_id").head(K).groupby("user_id")["product_id"].agg(list).to_dict()


def evaluer_buy_again(history, catalog, debut_test, fin) -> None:
    passe = history[history["order_date"] < debut_test]
    model = BuyAgain()
    model.fit(passe, catalog)

    validation = jeu_de_donnees(passe, debut_test - pd.Timedelta(days=FENETRE), debut_test)
    test = jeu_de_donnees(history, debut_test, fin)
    paniers = paniers_suivants(history, debut_test, fin)

    # Baseline de fréquence : part des commandes passées qui contiennent le produit
    test["baseline_frequence"] = test["part_commandes"]
    seuils = {"baseline_frequence": choisir_seuil(validation["achete"],
                                                  validation["part_commandes"])}
    for nom, candidat in model.candidats.items():
        test[nom] = candidat.predict_proba(test[FEATURES])[:, 1]
        seuils[nom] = model.seuils[nom]

    lignes = {}
    for nom, seuil in seuils.items():
        propose = (test[nom] >= seuil).astype(int)
        lignes[nom] = {
            "PR-AUC": average_precision_score(test["achete"], test[nom]),
            "seuil": seuil,
            "precision": precision_score(test["achete"], propose, zero_division=0),
            "rappel": recall_score(test["achete"], propose),
            "F1": f1_score(test["achete"], propose),
            **mesurer(top_k(test, nom), paniers),
        }

    print("\n=== Buy it again (test) ===")
    print(f"{len(test)} couples, {test['achete'].mean():.1%} repris à la commande suivante")
    print(pd.DataFrame(lignes).T.round(4).to_string())
    print(f"Algorithme gardé (PR-AUC en validation) : {model.choisi}")


def matrices(hybrid: Hybrid, users: list) -> dict:
    # Pour chaque signal, une matrice villageois x produit
    signaux = [hybrid.signaux(uid) for uid in users]
    return {nom: np.vstack([s[nom] for s in signaux]) for nom in signaux[0]}


def listes_depuis(scores: np.ndarray, users: list, produits: np.ndarray) -> dict:
    ordre = np.argsort(-scores, axis=1, kind="stable")[:, :K]
    return {uid: list(produits[ordre[i]]) for i, uid in enumerate(users)}


def factorisation(hybrid: Hybrid, users: list) -> np.ndarray:
    # Factorisation de matrice (SVD tronquée) sur la même matrice que le kNN
    matrice = np.log1p(hybrid.achats)
    svd = TruncatedSVD(n_components=32, random_state=0)
    reconstruite = svd.inverse_transform(svd.fit_transform(matrice))
    lignes = [hybrid.users[uid] for uid in users]
    return np.vstack([normaliser(np.clip(reconstruite[i], 0, None)) for i in lignes])


def chercher_poids(signaux: dict, users, produits, paniers) -> dict:
    # Essaie toutes les combinaisons de poids (pas de 0.05, total = 1), garde le meilleur NDCG
    noms = list(signaux)
    meilleur, meilleur_score = None, -1.0
    for parts in itertools.product(range(21), repeat=len(noms) - 1):
        if sum(parts) > 20:
            continue
        poids = dict(zip(noms, [p / 20 for p in parts] + [(20 - sum(parts)) / 20]))
        scores = sum(poids[n] * signaux[n] for n in noms)
        valeur = mesurer(listes_depuis(scores, users, produits), paniers)[f"NDCG@{K}"]
        if valeur > meilleur_score:
            meilleur, meilleur_score = poids, valeur
    return meilleur


def evaluer_hybride(history, catalog, debut_test, fin) -> None:
    # 1. Choix des poids sur la période de validation (jamais sur le test)
    debut_validation = debut_test - pd.Timedelta(days=FENETRE)
    hybrid = Hybrid()
    hybrid.fit(history[history["order_date"] < debut_validation], catalog)
    paniers = paniers_suivants(history, debut_validation, debut_test)
    paniers = {uid: p for uid, p in paniers.items() if uid in hybrid.users}
    users = list(paniers)
    poids = chercher_poids(matrices(hybrid, users), users, hybrid.produits, paniers)
    print("\n=== Recommended for you ===")
    print(f"Meilleurs poids en validation : {poids}")
    print(f"Poids utilisés par le modèle  : {hybrid.poids}")

    # 2. Comparaison sur le test
    passe = history[history["order_date"] < debut_test]
    hybrid = Hybrid()
    hybrid.fit(passe, catalog)
    popular, habitual = Popular(), Habitual()
    popular.fit(passe, catalog)
    habitual.fit(passe, catalog)

    paniers = paniers_suivants(history, debut_test, fin)
    paniers = {uid: p for uid, p in paniers.items() if uid in hybrid.users}
    users = list(paniers)
    signaux = matrices(hybrid, users)
    ile = [s["product_id"] for s in popular.recommend(villager_id=None, k=K)]
    habituels = habitual.per_user.sort_values("dates", ascending=False)

    approches = {
        "populaire": {uid: ile for uid in users},
        "habituel": habituels.groupby("user_id")["product_id"].agg(list).to_dict(),
        "contenu seul": listes_depuis(signaux["contenu"], users, hybrid.produits),
        "kNN item-item seul": listes_depuis(signaux["collaboratif"], users, hybrid.produits),
        "factorisation seule": listes_depuis(
            factorisation(hybrid, users), users, hybrid.produits
        ),
        "hybride": listes_depuis(
            sum(hybrid.poids[n] * signaux[n] for n in signaux), users, hybrid.produits
        ),
    }

    lignes = {}
    for nom, listes in approches.items():
        proposes = {pid for uid in users for pid in listes.get(uid, [])[:K]}
        lignes[nom] = {
            **mesurer(listes, paniers),
            "couverture": len(proposes) / len(catalog),
        }
    print(f"\nTest sur {len(users)} villageois (classements sans filtre allergènes)")
    print(pd.DataFrame(lignes).T.round(4).to_string())


def masquer(passe: pd.DataFrame, nouveaux: set, n) -> pd.DataFrame:
    # Pour les « nouveaux » seulement, ne garde que leurs n dernières commandes (n = 0 : aucune).
    # Les autres villageois gardent tout leur historique.
    if n is None:
        return passe
    rang = passe.groupby("user_id")["order_date"].rank(method="dense", ascending=False)
    return passe[~passe["user_id"].isin(nouveaux) | (rang <= n)]


def listes_courbe(visible, catalog, preferences, users: list) -> dict:
    """Entraîne les trois approches sur l'historique visible et classe pour ces villageois."""
    hybrid, popular, cold = Hybrid(), Popular(), ColdStart()
    hybrid.fit(visible, catalog)
    popular.fit(visible, catalog)
    cold.fit(visible, catalog, preferences)

    ile = [s["product_id"] for s in popular.recommend(villager_id=None, k=K)]
    return {
        "populaire": {uid: ile for uid in users},
        "cold start (préférences)": {
            uid: [s["product_id"] for s in cold.recommend(uid, k=K, context={"sans_filtre": True})]
            for uid in users
        },
        "hybride": listes_depuis(
            sum(hybrid.poids[nom] * m for nom, m in matrices(hybrid, users).items()),
            users, hybrid.produits,
        ),
    }


def evaluer_courbe(history, catalog, debut_test, fin) -> pd.DataFrame:
    """Qualité en fonction du nombre de commandes visibles d'un nouveau villageois."""
    passe = history[history["order_date"] < debut_test]
    preferences = pd.read_csv(DATA_DIR / "flowshopper_users.csv").rename(columns=str.strip)

    # Mêmes villageois pour tous les points : ceux qui avaient déjà commandé avant la coupure
    paniers = paniers_suivants(history, debut_test, fin)
    paniers = {uid: p for uid, p in paniers.items() if uid in set(passe["user_id"])}
    users = sorted(paniers)
    # Tirage fixe, pour obtenir la même courbe à chaque lancement
    melange = np.random.default_rng(0).permutation(users)
    groupes = [list(g) for g in np.array_split(melange, GROUPES)]

    lignes = []
    for n in HISTORIQUES:
        # Sans masquage, un seul entraînement suffit pour tout le monde
        listes = {}
        for nouveaux in [users] if n is None else groupes:
            visible = masquer(passe, set(nouveaux), n)
            for nom, par_user in listes_courbe(visible, catalog, preferences, nouveaux).items():
                listes.setdefault(nom, {}).update(par_user)

        for nom, par_user in listes.items():
            lignes.append({"commandes_visibles": -1 if n is None else n, "approche": nom,
                           **mesurer(par_user, paniers)})

    courbe = pd.DataFrame(lignes)
    print(f"\n=== Courbe « historique masqué » ({len(users)} villageois) ===")
    print(courbe.pivot(index="commandes_visibles", columns="approche", values=f"NDCG@{K}")
          .round(4).to_string())
    return courbe


def tracer_courbe(courbe: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    SORTIE.mkdir(exist_ok=True)
    courbe.to_csv(SORTIE / "courbe_historique.csv", index=False)

    # Abscisse : un cran par valeur testée ; la dernière (-1) est « tout l'historique »
    etiquettes = [("tout" if n == -1 else str(n)) for n in sorted(courbe["commandes_visibles"].unique(),
                                                                key=lambda n: 10**6 if n == -1 else n)]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4), sharex=True)
    for ax, metrique in zip(axes, [f"Precision@{K}", f"Recall@{K}", f"NDCG@{K}"]):
        for nom, groupe in courbe.groupby("approche"):
            groupe = groupe.assign(x=groupe["commandes_visibles"].map(lambda n: 10**6 if n == -1 else n))
            groupe = groupe.sort_values("x")
            ax.plot(range(len(groupe)), groupe[metrique], marker="o", label=nom)
        ax.set_title(metrique)
        ax.set_xticks(range(len(etiquettes)), etiquettes)
        ax.set_xlabel("commandes visibles du nouveau villageois")
        ax.grid(alpha=0.3)
    axes[0].legend()
    fig.tight_layout()
    fig.savefig(SORTIE / "courbe_historique.png", dpi=130)
    print(f"Courbe enregistrée dans {SORTIE}")


def main() -> None:
    history = preparer(pd.read_csv(DATA_DIR / "flowshopper_orders.csv").rename(columns=str.strip))
    catalog = pd.read_csv(DATA_DIR / "flowshopper_catalog.csv").rename(columns=str.strip)
    fin = history["order_date"].max() + pd.Timedelta(days=1)
    debut_test = fin - pd.Timedelta(days=FENETRE)
    print(f"Test : commandes à partir du {debut_test.date()}")

    evaluer_buy_again(history, catalog, debut_test, fin)
    evaluer_hybride(history, catalog, debut_test, fin)
    tracer_courbe(evaluer_courbe(history, catalog, debut_test, fin))


if __name__ == "__main__":
    main()
