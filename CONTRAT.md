# CONTRAT.md

**Version : 0.3**

## Rôle du fichier

Ce fichier décrit les routes du service de recommandation (équipe IA) que le site (équipe Web) peut appeler.

## Format d'une suggestion

Toutes les routes de recommandation renvoient la même liste :

```json
[
  { "product_id": "P-0012", "score": 2.0, "reason": "Acheté à 2 dates sur vos 2 : Pomme" }
]
```

- `product_id` : identifiant du catalogue (texte).
- `score` : nombre servant uniquement à trier. Pas d'unité, pas de borne.
- `reason` : phrase courte en français, affichable telle quelle.

## Règles communes

- **Allergènes** : aucune suggestion ne contient un produit portant un allergène déclaré par le villageois. Le filtre est appliqué avant de couper à `k`. Un produit dont les allergènes sont inconnus n'est jamais considéré comme sûr.
- **Panne** : si le service ne répond pas, ou si le modèle demandé n'est pas disponible, il renvoie `503`. Le site affiche alors « Populaire », ou rien si Populaire est aussi indisponible.
- **Paramètre `k`** : entier entre 1 et 50, défaut 10.

## Routes disponibles

| Route | Paramètres | Usage |
|---|---|---|
| `GET /reco/popular` | `villager_id` (facultatif), `k` | Populaire sur l'île |
| `GET /reco/usual` | `villager_id` (facultatif), `k` | Vos produits habituels |
| `GET /reco/buy-again` | `villager_id` (obligatoire), `k` | Ce que vous rachetez |
| `GET /reco/similar` | `product_id` (obligatoire), `k` | Produits proches d'un produit |
| `GET /reco/for-you` | `villager_id` (obligatoire), `k` | Recommandé pour vous (hybride) |
| `POST /events` | Corps : liste d'événements (voir plus bas) | Le site envoie ce que fait le villageois |
| `DELETE /villagers/{id}` | `id` | Efface ses données chez nous (RGPD) |

## Réponses par route

### `GET /reco/popular?k=3`

```json
[
  { "product_id": "P-0012", "score": 5974.0, "reason": "Parmi les plus achetés sur l'île : Pain" },
  { "product_id": "P-0004", "score": 4120.0, "reason": "Parmi les plus achetés sur l'île : Lait" },
  { "product_id": "P-0031", "score": 3055.0, "reason": "Parmi les plus achetés sur l'île : Oeufs" }
]
```

### `GET /reco/usual?villager_id=V-001&k=3`

Le villageois sans historique reçoit `[]` (200), pas une erreur.

```json
[
  { "product_id": "P-0012", "score": 8.0, "reason": "Acheté à 8 dates sur vos 10 : Pain" },
  { "product_id": "P-0004", "score": 5.0, "reason": "Acheté à 5 dates sur vos 10 : Lait" }
]
```

### `GET /reco/buy-again?villager_id=V-001&k=3`

Produits déjà achetés par ce villageois, classés par récence du dernier achat.

```json
[
  { "product_id": "P-0004", "score": 3.0, "reason": "Acheté il y a 3 semaines : Lait" }
]
```

### `GET /reco/similar?product_id=P-0012&k=3`

Produits proches du produit donné, selon le nom et les caractéristiques du catalogue.

```json
[
  { "product_id": "P-0013", "score": 0.91, "reason": "Proche de Pain : même catégorie, nom voisin" }
]
```

Produit inconnu : `404` avec `{ "detail": "Produit inconnu" }`.

### `GET /reco/for-you?villager_id=V-001&k=3`

Mélange les routes précédentes. Si l'historique du villageois est trop court (seuil à fixer), la réponse vient du cold start : populaire, avec une raison dédiée.

```json
[
  { "product_id": "P-0012", "score": 6.2, "reason": "Vos achats habituels et les produits populaires" },
  { "product_id": "P-0031", "score": 3.1, "reason": "Vos achats habituels et les produits populaires" }
]
```

Nouveau villageois (cold start) :

```json
[
  { "product_id": "P-0012", "score": 5974.0, "reason": "Nouveau sur l'île : parmi les plus achetés" }
]
```

### `POST /events`

Corps proposé (à valider avec l'équipe Web) :

```json
[
  { "villager_id": "V-001", "product_id": "P-0012", "type": "achat", "date": "2026-11-28" }
]
```

Réponse : `202`, sans contenu.

### `DELETE /villagers/{id}`

Efface tous les événements et agrégats de ce villageois, chez nous. Réponse : `204`, sans contenu.

## Erreurs

| Code | Quand | Corps |
|---|---|---|
| `200` | Villageois sans historique (`usual`, `buy-again`) | `[]` |
| `404` | Produit inconnu (`similar`) | `{ "detail": "Produit inconnu" }` |
| `422` | Paramètre invalide (ex. `k=0`) | Détail FastAPI |
| `503` | Modèle indisponible | `{ "detail": "Modèle indisponible" }` |

## Routes retirées du MVP

- Stock et préférences : à remettre avant la livraison, avec le filtrage des allergènes.

---
Version 0.3