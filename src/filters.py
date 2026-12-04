"""
Rôle de ce fichier : retirer des recommandations les produits qui contiennent
un allergène déclaré par le villageois.

Le fichier charge lui-même les préférences et le catalogue, une seule fois,
au chargement du module. Il n'importe ni api.py ni habitual.py,
pour éviter les imports circulaires.

Utilisation : filters(table, villager_id) renvoie la table sans les produits à risque.

Ce que le villageois a déclaré vient, dans l'ordre :
1. du profil reçu par l'API (PUT /villagers/{id}) ;
2. du CSV des utilisateurs (sauf s'il a été effacé) ;
3. sinon de ce que le site passe dans la requête (villageois sans consentement).
Exception pour les allergènes : ceux de la requête s'ajoutent toujours à ceux du
profil ou du CSV. La requête peut ajouter une restriction, jamais en enlever.
"""

import os

import pandas as pd

from paths import DATA_DIR
from src.events import store

# Les allergènes sont écrits "cacahuète | lait" : on coupe sur ce caractère
SEPARATEUR = "|"

# Date de modification déjà lue pour le fichier des utilisateurs
last_update = None
# Données gardées en mémoire entre deux appels
preferences = None
allergenes_par_produit = None

def update_data() -> None:
    # Permet de modifier les variables globales ci-dessus
    global last_update, preferences, allergenes_par_produit

    # Date de modification actuelle du fichier des utilisateurs
    date_preferences = os.path.getmtime(DATA_DIR / "flowshopper_users.csv")

    # Même date que la dernière fois : rien n'a changé, on sort sans rien relire
    if date_preferences == last_update:
        return

    # Le fichier a changé : on mémorise sa nouvelle date
    last_update = date_preferences

    # Relecture des préférences ; rename(columns=str.strip) enlève les espaces dans les en-têtes
    preferences = pd.read_csv(DATA_DIR / "flowshopper_users.csv").rename(columns=str.strip)

    # Relecture du catalogue, nécessaire pour connaître les allergènes de chaque produit
    catalog = pd.read_csv(DATA_DIR / "flowshopper_catalog.csv").rename(columns=str.strip)

    # Table id -> allergènes ; les ids en texte évitent les soucis texte/nombre
    allergenes_par_produit = catalog.assign(id=catalog["id"].astype(str)).set_index("id")["allergens"]
    

def nettoyer(valeurs) -> list[str]:
    # Enlève les espaces, met en minuscules, ignore les valeurs vides
    return [v.strip().lower() for v in valeurs if v and v.strip()]


def decouper_liste(texte) -> list[str]:
    # "a|b" -> ["a", "b"] ; case vide (NaN) -> []. La casse est gardée (catégories).
    if pd.isna(texte):
        return []
    return [m.strip() for m in str(texte).split(SEPARATEUR) if m.strip()]


def ligne_csv(villager_id):
    # Ligne de ce villageois dans le CSV des utilisateurs, ou None s'il n'y est pas.
    # str() des deux côtés évite les soucis texte/nombre.
    lignes = preferences[preferences["user_id"].astype(str) == str(villager_id)]
    return None if lignes.empty else lignes.iloc[0]


def declare(villager_id, champ_profil: str, colonne_csv: str, requete) -> list[str]:
    """Ce que ce villageois a déclaré (allergènes, régimes...), selon l'ordre du docstring."""
    update_data()
    if villager_id is not None:
        vid = str(villager_id)

        # 1. Profil reçu de l'API
        if vid in store.profils:
            return nettoyer(getattr(store.profils[vid], champ_profil))

        # 2. CSV : une ligne présente fait foi, même si la case est vide.
        #    Un villageois effacé n'a plus de CSV : on ne se sert plus de ses données.
        ligne = None if vid in store.effaces else ligne_csv(vid)
        if ligne is not None:
            return nettoyer(decouper_liste(ligne[colonne_csv]))

    # 3. Villageois inconnu, effacé ou absent : seule la requête compte
    return nettoyer(requete or [])


def allergenes_declares(villager_id, requete=None) -> list[str]:
    # Profil ou CSV, plus la requête : une case vide chez nous n'annule pas la requête
    connus = declare(villager_id, "allergens", "declared_allergens", None)
    # | réunit les deux ensembles, sans doublon
    return sorted(set(connus) | set(nettoyer(requete or [])))


def regimes_declares(villager_id, requete=None) -> list[str]:
    return declare(villager_id, "diets", "declared_diets", requete)


# Régime déclaré -> labels acceptés dans le catalogue ("vegan" convient aussi à "vegetarian")
REGIMES = {
    "vegan": {"vegan"},
    "vegetarian": {"vegan", "vegetarian"},
    "gluten_free": {"gluten_free"},
}


def respecte_regimes(category, labels, regimes: list[str]) -> bool:
    # Le régime ne s'applique qu'à l'alimentaire (les autres produits n'ont pas de label de régime)
    if category != "Food":
        return True
    ensemble = set(decouper_liste(labels))
    # Chaque régime déclaré doit être couvert par au moins un label du produit
    # & garde les labels communs : un résultat vide veut dire « régime non respecté »
    return all(ensemble & REGIMES.get(r, set()) for r in regimes)


def filtrer_regimes(table, regimes: list[str]):
    """Garde les produits compatibles avec les régimes. La table doit avoir category et labels."""
    if not regimes or "labels" not in table.columns:
        return table
    compatibles = [respecte_regimes(r.category, r.labels, regimes) for r in table.itertuples()]
    return table[compatibles]


def est_a_risque(product_id, declares: list[str]) -> bool:
    """Vrai si le produit doit être retiré pour ces allergènes déclarés."""
    # Produit absent du catalogue : par précaution, on le retire
    if str(product_id) not in allergenes_par_produit.index:
        return True
    allergenes = nettoyer(decouper_liste(allergenes_par_produit.loc[str(product_id)]))
    # Allergènes inconnus (case vide) : on ne considère jamais le produit comme sûr
    if not allergenes:
        return True
    return any(a in declares for a in allergenes)


def filters(table, villager_id, allergenes=None):
    """Retire les produits à risque.

    allergenes : liste passée dans la requête, ajoutée à ce que le villageois a déjà
    déclaré chez nous.
    """
    declares = allergenes_declares(villager_id, allergenes)

    # Rien déclaré : rien à filtrer
    if not declares:
        return table

    # Une valeur vrai/faux par ligne ; ~ l'inverse pour ne garder que les produits sûrs
    a_retirer = table["product_id"].apply(lambda pid: est_a_risque(pid, declares))
    return table[~a_retirer]
