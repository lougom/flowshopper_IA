# flowshopper_IA

Service de recommandation de Flowshopper, la boutique en ligne de l'île de Nook.
Il répond au site (équipe Web) avec des suggestions de produits : populaires, habituelles, à racheter, proches d'un produit, ou « choisies pour vous ».

Les formats d'échange sont décrits dans [CONTRAT.md](CONTRAT.md). Les résultats des modèles sont dans [RESULTATS_MODELES.md](RESULTATS_MODELES.md).

## Démarrer

Il faut [uv](https://docs.astral.sh/uv/) et Python 3.11 ou plus.

```bash
uv sync                  # installe les dépendances
uv run python main.py    # lance l'API sur http://127.0.0.1:8000
```

La documentation interactive des routes est sur http://127.0.0.1:8000/docs.

### Les données

Trois fichiers CSV sont attendus dans un dossier `data/` : `flowshopper_orders.csv`, `flowshopper_catalog.csv` et `flowshopper_users.csv`. Le dossier est cherché automatiquement en remontant depuis ce repo (voir `paths.py`), donc il peut se trouver à la racine du monorepo.

L'API relit les CSV et réentraîne les modèles dès qu'un fichier change.

## Les routes

| Route | Rôle |
|---|---|
| `GET /reco/popular` | Les plus achetés sur l'île |
| `GET /reco/usual` | Les produits habituels d'un villageois |
| `GET /reco/buy-again` | Ce qu'il va probablement racheter |
| `GET /reco/similar` | Produits proches d'un produit donné |
| `GET /reco/for-you` | Mélange personnalisé ; cold start pour un nouveau villageois |
| `GET /reco/cold-start` | Populaires adaptés aux préférences déclarées |
| `POST /reco/search-reorder` | Réordonne les résultats d'une recherche |
| `POST /events` | Reçoit les événements du site |
| `PUT /villagers/{id}` | Reçoit le profil d'un villageois |
| `DELETE /villagers/{id}` | Efface un villageois (RGPD) |
| `DELETE /villagers/{id}/profile` | Oublie ses préférences, garde l'identifiant |
| `PUT /products/{id}/availability` | Reçoit une rupture ou un retour en stock |

Exemple :

```bash
curl "http://127.0.0.1:8000/reco/for-you?villager_id=V-0001&k=3"
```

```json
[
  { "product_id": "FS-0012", "score": 0.82, "reason": "Vous l'achetez souvent (8 fois) : Pain" }
]
```

Règles communes :
- `k` va de 1 à 50 (10 par défaut), sinon `422`.
- Aucune suggestion ne contient un allergène déclaré. Un produit aux allergènes inconnus n'est jamais proposé à qui a déclaré un allergène.
- Un produit en rupture, ou que le villageois a choisi d'ignorer, n'est pas proposé.
- Si un modèle tombe, la réponse est `503`.
- Pour un villageois sans consentement à la personnalisation, le site passe `allergens` et `diets` dans la requête (ex. `allergens=milk,nuts`).

## Les modèles

Tous sont dans `src/models/` et suivent la forme décrite dans `src/interface.py` (`fit` puis `recommend`).

| Modèle | Idée |
|---|---|
| `popular` | Total acheté par produit |
| `habitual` | Produits achetés à beaucoup de dates par le villageois |
| `buy_again` | Probabilité de rachat à la prochaine commande (gradient boosting) |
| `similar` | Proximité de nom et de catégorie dans le catalogue |
| `hybrid` | Habitude, kNN item-item, contenu et popularité, pondérés |
| `cold_start` | Populaires, catégories préférées en tête, régime respecté |

Un villageois sans aucune commande reçoit le cold start sur `for-you`.

Le filtre allergènes (`src/filters.py`) s'applique avant de couper à `k`, pour que la liste reste pleine.

## Organisation

```
main.py              lance l'API
paths.py             trouve le dossier data/
src/api/api.py       les routes
src/events.py        événements, profils, stock en direct (en mémoire)
mocks/               mock du site
src/filters.py       allergènes et régimes
src/interface.py     la forme commune des modèles
src/models/          les modèles
scripts/             évaluation des modèles
tests/               tests pytest
```

Les événements, profils et ruptures sont gardés en mémoire (mock, seuls les effacements sont écrits sur disque) : ils influencent les suggestions tout de suite, mais les modèles ne se réentraînent que sur les CSV.

## Mock du site et Docker

La reco lancée, on lui envoie un lot d'événements d'exemple (contrat, section 4) :

```bash
uv run python -m mocks.site_mock    # RECO_API_URL pour viser une autre adresse
```

Avec Docker, depuis la racine du monorepo : `docker compose up --build reco` (port 8001 sur la machine, `reco:8000` entre services).

Chaque réponse de `/reco/*` porte un en-tête `X-Request-Id`. Les villageois effacés sont gardés dans `effaces.json` (variable `RECO_ERASED_FILE`), pour rester effacés après un redémarrage.

## Tests et qualité

```bash
uv run pytest            # tests
uv run ruff check .      # style
```

La CI (`.github/workflows/tests.yml`) lance ruff, compile le code et exige 60 % de couverture.

## Évaluer les modèles

```bash
uv run python -m scripts.evaluer_modeles
```

Les modèles ne voient que les commandes d'avant une date de coupure, et on compare leurs suggestions à la première commande qui suit. Le script calcule Precision@10, Recall@10 et NDCG@10, puis trace la courbe « historique masqué » : on ne garde que les N dernières commandes de chaque villageois pour voir comment la qualité évolue.

La courbe est écrite dans `resultats/courbe_historique.png` et `.csv`, dans ce dépôt. Compte environ 4 minutes.

## Commits

Les messages suivent la convention Karma : `type(scope): sujet`, par exemple `feat(api): add availability route`.
