# Contrat de la reco Flowshopper

Version : v0.5 (01/12/2026)

## Format commun d'une suggestion

Toutes les routes de suggestion renvoient une liste de cette forme :

```json
[
  { "product_id": "FS-0012", "score": 2.0, "reason": "Acheté à 2 dates sur vos 2 : Pain" }
]
```

- `product_id` : identifiant du catalogue (texte).
- `score` : sert uniquement à trier.
- `reason` : phrase courte en français, affichable telle quelle.

## Règles

- **Allergènes** : aucune suggestion ne contient un produit portant un allergène déclaré. Un produit aux allergènes inconnus (case vide) est retiré dès que le villageois a déclaré au moins un allergène. Si rien n'est déclaré, rien n'est retiré. Sans `villager_id`, aucun filtre n'est appliqué.
- **Filtre avant coupe** : le filtre s'applique avant de couper à `k`, pour que la liste reste pleine.
- **`k`** : entier de 1 à 50, défaut 10. Hors de cette plage : `422`.
- **Panne** : si le modèle est indisponible, réponse `503`.

---

## `GET /reco/popular`

Paramètres : `k` (facultatif).

Requête : `GET /reco/popular?k=3`

Réponse `200` :

```json
[
  { "product_id": "FS-0012", "score": 5974.0, "reason": "Parmi les plus achetés sur l'île : Pain" },
  { "product_id": "FS-0004", "score": 4120.0, "reason": "Parmi les plus achetés sur l'île : Lait" },
  { "product_id": "FS-0031", "score": 3055.0, "reason": "Parmi les plus achetés sur l'île : Oeufs" }
]
```

Statut : fait.

---

## `GET /reco/usual`

Paramètres : `villager_id` (facultatif : sans lui, classement de l'île), `k` (facultatif).

Requête : `GET /reco/usual?villager_id=V-0001&k=2`

Réponse `200` :

```json
[
  { "product_id": "FS-0012", "score": 8.0, "reason": "Acheté à 8 dates sur vos 10 : Pain" },
  { "product_id": "FS-0004", "score": 5.0, "reason": "Acheté à 5 dates sur vos 10 : Lait" }
]
```

Villageois sans historique : `200` avec `[]`, pas une erreur.

Statut : fait. Le filtre allergènes est en cours d'intégration dans `recommend`.

---

## `GET /reco/buy-again`

Paramètres : `villager_id` (obligatoire), `k` (facultatif).

Produits déjà achetés par ce villageois, classés par date du dernier achat (le plus récent d'abord).

Requête : `GET /reco/buy-again?villager_id=V-0001&k=2`

Réponse `200` (exemple proposé) :

```json
[
  { "product_id": "FS-0004", "score": 3.0, "reason": "Acheté il y a 3 semaines : Lait" },
  { "product_id": "FS-0012", "score": 2.0, "reason": "Acheté il y a 6 semaines : Pain" }
]
```

Villageois sans historique : `200` avec `[]`.

Statut : à faire.

---

## `GET /reco/similar`

Paramètres : `product_id` (obligatoire), `k` (facultatif).

Produits proches du produit donné, d'après le nom et la catégorie du catalogue. Le produit lui-même n'apparaît pas dans la liste.

Requête : `GET /reco/similar?product_id=FS-0012&k=2`

Réponse `200` (exemple proposé) :

```json
[
  { "product_id": "FS-0013", "score": 0.91, "reason": "Proche de Pain : même catégorie, nom voisin" },
  { "product_id": "FS-0020", "score": 0.74, "reason": "Proche de Pain : même catégorie" }
]
```

Produit inconnu : `404` avec `{ "detail": "Produit inconnu" }`.

Statut : à faire.

---

## `GET /reco/for-you`

Paramètres : `villager_id` (obligatoire), `k` (facultatif).

Mélange l'historique du villageois et les produits populaires. Si son historique est trop court (seuil à fixer), la réponse vient du cold start : populaire, avec une raison dédiée.

Requête : `GET /reco/for-you?villager_id=V-0001&k=2`

Réponse `200` (villageois avec historique, exemple proposé) :

```json
[
  { "product_id": "FS-0012", "score": 6.2, "reason": "Vos achats habituels et les produits populaires" },
  { "product_id": "FS-0031", "score": 3.1, "reason": "Vos achats habituels et les produits populaires" }
]
```

Réponse `200` (nouveau villageois, cold start, exemple proposé) :

```json
[
  { "product_id": "FS-0012", "score": 5974.0, "reason": "Nouveau sur l'île : parmi les plus achetés" }
]
```

Statut : à faire. Seuil de l'historique à fixer.

---

## `POST /events`

Corps : liste d'événements envoyés par le site.

Requête (format proposé, à valider avec l'équipe Web) :

```json
[
  { "villager_id": "V-0001", "product_id": "FS-0012", "type": "achat", "date": "2026-11-28" }
]
```

Réponse `202`, sans contenu.

Statut : à faire. Format à valider avec l'équipe Web.

---

## `DELETE /villagers/{id}`

Paramètre : `id` (le villageois).

Requête : `DELETE /villagers/V-0001`

Efface les événements et agrégats de ce villageois. Réponse `204`, sans contenu. Un identifiant inconnu ou déjà effacé est aussi traité comme un succès (`204`).

Statut : à faire.

---

## Erreurs communes

| Code | Quand | Corps |
|---|---|---|
| `200` | Villageois sans historique | `[]` |
| `404` | Produit inconnu (`similar`) | `{ "detail": "Produit inconnu" }` |
| `422` | Paramètre invalide (ex. `k=0`) | Détail FastAPI |
| `503` | Modèle indisponible | `{ "detail": "Modèle indisponible" }` |

## Points ouverts

- Format du corps de `POST /events` (équipe Web).
- Seuil de l'historique pour passer du cold start à `for-you`.
- Entrée `DECISIONS.md` pour la règle des allergènes inconnus.