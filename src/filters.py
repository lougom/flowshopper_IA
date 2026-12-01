"""
Rôle de ce fichier : retirer des recommandations les produits qui contiennent
un allergène déclaré par le villageois.

Le fichier charge lui-même les préférences et le catalogue, une seule fois,
au chargement du module. Il n'importe ni api.py ni habitual.py,
pour éviter les imports circulaires.

Utilisation : filters(table, villager_id) renvoie la table sans les produits à risque.
"""

import pandas as pd
import os
from paths import DATA_DIR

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
    

def decouper_allergenes(texte):
   
    # Case vide (NaN) : aucun allergène connu
    if pd.isna(texte):
        return []
    # Coupe sur "|", enlève les espaces, met en minuscules, ignore les morceaux vides
    return [a.strip().lower() for a in str(texte).split(SEPARATEUR) if a.strip() != ""]


def filters(table, villager_id):
    update_data()

    # Pas d'identifiant (île entière) : pas de préférences à appliquer
    if villager_id is None:
        return table

    # Lignes de ce villageois ; str() des deux côtés évite les soucis texte/nombre
    lignes = preferences[preferences["user_id"].astype(str) == str(villager_id)]

    # Villageois inconnu : rien n'a été déclaré
    if lignes.empty:
        return table

    # Ses allergènes déclarés, sous forme de liste
    declares = decouper_allergenes(lignes["declared_allergens"].iloc[0])

    # Rien déclaré : rien à filtrer
    if not declares:
        return table

    def doit_etre_retire(product_id):
        # Produit absent du catalogue : par précaution, on le retire
        if str(product_id) not in allergenes_par_produit.index:
            return True
        allergenes = decouper_allergenes(allergenes_par_produit.loc[str(product_id)])
        # Allergènes inconnus : on ne considère jamais le produit comme sûr
        if not allergenes:
            return True
        # Retiré si au moins un de ses allergènes est dans ceux déclarés
        return any(a in declares for a in allergenes)

    # Une valeur vrai ou faux par ligne, puis ~ inverse pour garder les produits sûrs
    a_retirer = table["product_id"].apply(doit_etre_retire)
    return table[~a_retirer]