"""Configuration du projet : les chemins utilisés partout dans le repo."""

from pathlib import Path


def trouver_data() -> Path:
    # Remonte depuis ce fichier et prend le premier dossier "data" trouvé
    for dossier in Path(__file__).resolve().parents:
        if (dossier / "data").is_dir():
               return dossier / "data"
    # Rien trouvé : on renvoie un chemin quand même, l'erreur viendra à la lecture du CSV
    return Path(__file__).resolve().parents[1] / "data"


DATA_DIR = trouver_data()