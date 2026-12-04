"""Modèle « Buy it again » : les produits déjà achetés qu'un villageois va reprendre.

Pour chaque couple (villageois, produit déjà acheté), le modèle estime la
probabilité que le produit soit dans la prochaine commande. Sous un seuil de
confiance, le produit n'est pas proposé.

Pas de fuite de données : les features sont calculées uniquement avec les
commandes passées avant une date de coupure, la cible vient d'après cette date.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.filters import filters
from src.interface import Suggestion

# Durée d'une fenêtre (en jours) et nombre de fenêtres d'entraînement
FENETRE = 21
NB_FENETRES = 6

# Beta < 1 : la précision compte plus que le rappel (mieux vaut ne rien proposer que se tromper)
BETA = 0.5

FEATURES = [
    # Villageois
    "nb_commandes", "taille_panier", "delai_commandes",
    # Produit
    "popularite", "taux_reachat",
    # Relation villageois / produit
    "nb_achats", "part_commandes", "part_recente", "jours_depuis", "commandes_depuis",
    "delai_moyen", "irregularite", "retard", "quantite_moyenne",
]


def preparer(history: pd.DataFrame) -> pd.DataFrame:
    # Copie, identifiants en texte et dates au format date
    history = history.copy()
    history["user_id"] = history["user_id"].astype(str)
    history["order_date"] = pd.to_datetime(history["order_date"])
    return history


def construire_features(passe: pd.DataFrame, dates_ref: pd.Series) -> pd.DataFrame:
    """Une ligne par (villageois, produit déjà acheté).

    passe : commandes connues au moment de la prédiction.
    dates_ref : pour chaque villageois, la date à laquelle on prédit.
    """
    # Un achat = (villageois, produit, date)
    achats = (
        passe.groupby(["user_id", "product_id", "order_date"], as_index=False)["quantity"]
        .sum()
        .sort_values(["user_id", "product_id", "order_date"])
    )

    # Numéro de chaque date de commande chez le villageois (1 = la plus ancienne)
    commandes = (
        passe[["user_id", "order_date"]]
        .drop_duplicates()
        .sort_values(["user_id", "order_date"])
    )
    commandes["rang"] = commandes.groupby("user_id").cumcount() + 1

    villageois = commandes.groupby("user_id")["order_date"].agg(["size", "min", "max"])
    villageois["nb_commandes"] = villageois["size"]
    # Délai moyen = durée entre la première et la dernière commande / nombre d'intervalles.
    # clip(lower=1) évite de diviser par zéro quand il n'y a qu'une commande.
    villageois["delai_commandes"] = (
        (villageois["max"] - villageois["min"]).dt.days
        / (villageois["size"] - 1).clip(lower=1)
    )
    lignes = passe[["user_id", "product_id", "order_date"]].drop_duplicates()
    villageois["taille_panier"] = lignes.groupby("user_id").size() / villageois["size"]

    achats = achats.merge(commandes, on=["user_id", "order_date"])
    nb_commandes = achats["user_id"].map(villageois["nb_commandes"])
    # Achat fait pendant les 5 dernières commandes du villageois
    achats["recent"] = achats["rang"] > nb_commandes - 5
    # Nombre de jours depuis l'achat précédent du même produit
    # diff() = différence avec la ligne précédente du même villageois et du même produit
    achats["ecart"] = achats.groupby(["user_id", "product_id"])["order_date"].diff().dt.days

    # agg : on résume tous les achats d'un couple (villageois, produit) en une seule ligne
    table = achats.groupby(["user_id", "product_id"], as_index=False).agg(
        nb_achats=("order_date", "size"),
        premier=("order_date", "min"),
        dernier=("order_date", "max"),
        dernier_rang=("rang", "max"),
        achats_recents=("recent", "sum"),
        delai_moyen=("ecart", "mean"),
        ecart_type=("ecart", "std"),
        quantite_moyenne=("quantity", "mean"),
    )

    # Produit : part des villageois qui l'ont acheté, et part de ceux qui l'ont repris
    acheteurs = table.groupby("product_id").size()
    reprises = table[table["nb_achats"] > 1].groupby("product_id").size()
    table["popularite"] = table["product_id"].map(acheteurs / passe["user_id"].nunique())
    table["taux_reachat"] = table["product_id"].map(
        reprises.reindex(acheteurs.index, fill_value=0) / acheteurs
    )

    table = table.join(
        villageois[["nb_commandes", "taille_panier", "delai_commandes"]], on="user_id"
    )
    table["date_ref"] = table["user_id"].map(dates_ref)
    table = table.dropna(subset=["date_ref"])

    table["part_commandes"] = table["nb_achats"] / table["nb_commandes"]
    table["part_recente"] = table["achats_recents"] / table["nb_commandes"].clip(upper=5)
    table["commandes_depuis"] = table["nb_commandes"] - table["dernier_rang"]
    table["jours_depuis"] = (table["date_ref"] - table["dernier"]).dt.days

    # Produit acheté une seule fois : on prend l'ancienneté du premier achat comme délai
    anciennete = (table["date_ref"] - table["premier"]).dt.days
    table["delai_moyen"] = table["delai_moyen"].fillna(anciennete)
    table["irregularite"] = (table["ecart_type"] / table["delai_moyen"]).fillna(1.0)
    table["retard"] = table["jours_depuis"] / table["delai_moyen"].clip(lower=1)

    return table.reset_index(drop=True)


def jeu_de_donnees(history: pd.DataFrame, debut: pd.Timestamp,
                   fin: pd.Timestamp) -> pd.DataFrame:
    """Features connues avant « debut », cible = première commande entre « debut » et « fin »."""
    passe = history[history["order_date"] < debut]
    futur = history[(history["order_date"] >= debut) & (history["order_date"] < fin)]
    if passe.empty or futur.empty:
        return pd.DataFrame(columns=FEATURES + ["user_id", "product_id", "achete"])

    prochaine = futur.groupby("user_id")["order_date"].min()
    table = construire_features(passe, prochaine)

    # Produits présents dans la prochaine commande de chaque villageois
    panier = futur[futur["order_date"] == futur["user_id"].map(prochaine)]
    panier = panier[["user_id", "product_id"]].drop_duplicates().assign(achete=1)
    table = table.merge(panier, on=["user_id", "product_id"], how="left")
    table["achete"] = table["achete"].fillna(0).astype(int)
    return table


def prochaines_dates(history: pd.DataFrame, fin: pd.Timestamp) -> pd.Series:
    """Date probable de la prochaine commande de chaque villageois.

    À l'entraînement, on prédit le jour de la commande suivante. En service, cette date
    est inconnue : dernière commande + délai habituel, au plus tôt le lendemain des données.
    """
    dates = history.groupby("user_id")["order_date"].agg(["min", "max", "nunique"])
    delai = (dates["max"] - dates["min"]).dt.days / (dates["nunique"] - 1).clip(lower=1)
    prevue = dates["max"] + pd.to_timedelta(delai.round(), unit="D")
    return prevue.clip(lower=fin)


def choisir_seuil(cible, scores) -> float:
    # Seuil qui donne le meilleur F-beta
    # On calcule la qualité pour tous les seuils possibles, puis on prend le meilleur
    precision, rappel, seuils = precision_recall_curve(cible, scores)
    denominateur = BETA**2 * precision + rappel
    f_beta = (1 + BETA**2) * precision * rappel / np.where(denominateur == 0, 1, denominateur)
    return float(seuils[np.argmax(f_beta[:-1])])


def nouveaux_candidats() -> dict:
    return {
        "regression_logistique": make_pipeline(
            StandardScaler(), LogisticRegression(max_iter=1000)
        ),
        "gradient_boosting": HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=200, random_state=0
        ),
    }


class Model:
    name = "buy_again"

    def __init__(self):
        self.candidats = {}           # les deux algorithmes entraînés
        self.choisi = None            # nom de celui qui est gardé
        self.seuils = {}              # seuil de confiance de chaque algorithme
        self.pr_auc_validation = {}   # PR-AUC de chaque algorithme en validation
        self.scores = pd.DataFrame()  # une ligne par (villageois, produit), avec son score

    @property
    def seuil(self) -> float:
        # Sans algorithme entraîné (trop peu de données), on ne coupe rien
        return self.seuils.get(self.choisi, 0.0)

    def fit(self, history: pd.DataFrame, catalog: pd.DataFrame) -> None:
        history = preparer(history)
        self.candidats, self.choisi = {}, None
        self.seuils, self.pr_auc_validation = {}, {}

        fin = history["order_date"].max() + pd.Timedelta(days=1)
        fenetre = pd.Timedelta(days=FENETRE)

        # La fenêtre la plus récente sert de validation, les précédentes d'entraînement
        validation = jeu_de_donnees(history, fin - fenetre, fin)
        # On recule dans le temps fenêtre par fenêtre pour fabriquer des exemples passés
        entrainement = [
            jeu_de_donnees(history, fin - (i + 1) * fenetre, fin - i * fenetre)
            for i in range(1, NB_FENETRES + 1)
        ]
        entrainement = [table for table in entrainement if not table.empty]

        # Il faut les deux réponses (acheté / pas acheté) pour apprendre
        if entrainement and not validation.empty:
            train = pd.concat(entrainement, ignore_index=True)
            if train["achete"].nunique() == 2 and validation["achete"].nunique() == 2:
                self._entrainer(train, validation)

        # Scores de tous les villageois, avec tout l'historique connu
        table = construire_features(history, prochaines_dates(history, fin))
        if self.choisi is None:
            # Repli sur la fréquence d'achat
            table["score"] = table["part_commandes"]
        else:
            table["score"] = self.candidats[self.choisi].predict_proba(table[FEATURES])[:, 1]

        self.scores = table.merge(
            catalog[["id", "name"]], left_on="product_id", right_on="id", how="left"
        )

    def _entrainer(self, train: pd.DataFrame, validation: pd.DataFrame) -> None:
        # 1. Les deux algorithmes apprennent sur le passé, on les compare en validation
        self.candidats = nouveaux_candidats()
        for nom, modele in self.candidats.items():
            modele.fit(train[FEATURES], train["achete"])
            scores = modele.predict_proba(validation[FEATURES])[:, 1]
            # PR-AUC : adaptée aux classes déséquilibrées (peu de produits repris)
            self.pr_auc_validation[nom] = average_precision_score(validation["achete"], scores)
            self.seuils[nom] = choisir_seuil(validation["achete"], scores)

        # 2. On garde le meilleur. Pas de réentraînement ensuite : le seuil de confiance
        # n'est valable que pour le modèle sur lequel il a été mesuré
        self.choisi = max(self.pr_auc_validation, key=self.pr_auc_validation.get)

    def recommend(self, villager_id: str, k: int = 10,
                  context: dict | None = None) -> list[Suggestion]:
        if villager_id is None:
            return []

        table = self.scores[self.scores["user_id"] == str(villager_id)]
        # Seulement les produits au-dessus du seuil de confiance
        table = table[table["score"] >= self.seuil].sort_values("score", ascending=False)
        if table.empty:
            return []

        # Filtre allergènes avant de couper à k, pour garder une liste pleine
        top = filters(table, villager_id, (context or {}).get("allergens")).head(k)

        return [
            {
                "product_id": row["product_id"],
                "score": round(float(row["score"]), 4),
                "reason": (
                    f"Acheté à {row['nb_achats']} dates sur vos {row['nb_commandes']}, "
                    f"dernier achat il y a {row['jours_depuis']:.0f} j : {row['name']}"
                ),
            }
            for _, row in top.iterrows()
        ]
