# Contrat de la reco Flowshopper

Version : v0.6 (02/12/2026), alignée sur le contrat d'interface v0.4 (sections 4, 5 et 6)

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

- **Allergènes** : aucune suggestion ne contient un produit portant un allergène déclaré. Un produit aux allergènes inconnus (case vide) est retiré dès que le villageois a déclaré au moins un allergène. Si rien n'est déclaré, rien n'est retiré. Les allergènes passés dans la requête s'ajoutent à ceux du profil ou du CSV, avec ou sans `villager_id`.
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

Paramètres : `villager_id` (obligatoire), `k` (facultatif).

Requête : `GET /reco/usual?villager_id=V-0001&k=2`

Réponse `200` :

```json
[
  { "product_id": "FS-0012", "score": 8.0, "reason": "Acheté à 8 dates sur vos 10 : Pain" },
  { "product_id": "FS-0004", "score": 5.0, "reason": "Acheté à 5 dates sur vos 10 : Lait" }
]
```

Villageois sans historique : `200` avec `[]`, pas une erreur.

Statut : fait.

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

Statut : fait.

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

Statut : fait.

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

Statut : fait. Seuil du cold start : moins d'**1 commande** (la courbe « historique masqué » montre que l'hybride bat déjà le cold start dès la première, NDCG@10 0,63 contre 0,19). Un villageois effacé est traité comme nouveau.

---

## `GET /reco/cold-start`

Paramètres : `villager_id` (facultatif), `k` (facultatif).

Produits populaires, avec les catégories préférées en tête et le régime respecté. Même format que les autres routes.

Statut : fait.

---

## Allergènes et régimes sans profil chez nous

Toutes les routes de suggestion acceptent `allergens` ; `popular`, `for-you` et `cold-start` acceptent aussi `diets` (listes séparées par des virgules, ex. `allergens=milk,nuts`). Le site les passe pour un villageois sans consentement à la personnalisation (contrat, section 6). Ils ne sont pas stockés. Un profil reçu par `PUT /villagers/{id}` prime sur le CSV. Les allergènes de la requête s'ajoutent dans tous les cas.

---

## `POST /events`

Corps : `{ "events": [ … ] }`, 100 événements au plus (sinon `422`), enveloppe et types de la section 4 du contrat d'interface.

Réponse `202` :

```json
{ "accepted": 98, "rejected": [{ "id": "…", "reason": "unknown_product" }] }
```

- Raisons : `invalid_schema`, `unknown_type`, `unknown_product`, `unknown_villager`, `consent_missing`, `too_old`.
- Idempotent : un `id` déjà reçu est ignoré et compte dans `accepted`.
- `consent_missing` : événement `analytics` (ne doit jamais arriver ici) ou `villagerId: null` hors `order_paid`.
- `recommendation_dismissed` : le produit n'est plus proposé à ce villageois pour cette feature.

Statut : fait, en mock (mémoire). Les événements ne réentraînent pas encore les modèles.

---

## `PUT /villagers/{id}`

Corps : `diets`, `allergens`, `favoriteCategories`, `suggestionCount`, `source`, `updatedAt`. Remplace tout le profil. Réponse `204`.

## `DELETE /villagers/{id}/profile`

Oublie préférences et événements, l'identifiant reste valide. Réponse `204`.

## `DELETE /villagers/{id}`

Efface profil, préférences et événements ; la reco ne se sert plus de son historique. Réponse `204`, aussi pour un identifiant inconnu ou déjà effacé.

## `PUT /products/{id}/availability`

Corps : `{ "available": false, "stock": 0, "updatedAt": "…" }`. Réponse `204` ; produit inconnu : `404`. Un produit `available: false` n'est jamais proposé. Un message plus ancien que le dernier connu est ignoré. Format à confirmer (issue #2).

Statut : fait, en mock (mémoire).

---

## `POST /reco/search-reorder`

Corps : `{ "villager_id": "V-0001", "query": "pain", "product_ids": ["FS-0001", "FS-0003"] }` (100 produits au plus, `villager_id` facultatif).

Réponse `200` : liste au format commun avec les mêmes produits, ceux que le villageois achète le plus d'abord. Aucun produit n'est ajouté ni retiré ; les produits jamais achetés gardent leur ordre. Un produit à risque (allergène déclaré ou inconnu) passe à la fin. Sans `villager_id`, ou pour un villageois effacé, l'ordre reçu est conservé.

Statut : fait.

---

## `requestId`

Chaque réponse de `/reco/*` porte l'en-tête `X-Request-Id` (UUID). Le corps reste la liste de la section 5. À valider avec l'équipe Web.

---

## Erreurs communes

| Code | Quand | Corps |
|---|---|---|
| `200` | Villageois sans historique | `[]` |
| `404` | Produit inconnu (`similar`) | `{ "detail": "Produit inconnu" }` |
| `404` | Villageois effacé (`usual`, `buy-again`) | `{ "detail": "Villageois effacé" }` |
| `422` | Paramètre invalide (ex. `k=0`) | Détail FastAPI |
| `503` | Modèle indisponible | `{ "detail": "Modèle indisponible" }` |

## Points ouverts

- Format de `PUT /products/{id}/availability` (issue #2).
- Les événements `order_paid` ne réentraînent pas encore les modèles (CSV seulement).
- Les schémas de `contract/schemas/` décrivent le format provisoire du mock (`{requestId, feature, items}`), différent de la section 5 : à trancher avant de poser le tag.
- Seuls les effacements survivent à un redémarrage ; événements, profils et ruptures sont en mémoire.
- Entrée `DECISIONS.md` pour la règle des allergènes inconnus.