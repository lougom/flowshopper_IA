# Résultats des modèles avancés (Personne 2)

Pour relancer, avec les trois CSV dans un dossier `data/` :

```
uv run python -m scripts.evaluer_modeles
```

Découpage temporel : les modèles ne voient que les commandes d'avant le 11/10/2026. On compare leurs suggestions à la première commande de chaque villageois après cette date.

## Buy it again

58 884 couples (villageois, produit déjà acheté), 27,3 % repris à la commande suivante.

| Approche | PR-AUC | Précision | Rappel | F1 | Precision@10 | Recall@10 | NDCG@10 |
|---|---|---|---|---|---|---|---|
| Baseline de fréquence | 0,713 | 0,753 | 0,513 | 0,610 | 0,718 | 0,389 | 0,752 |
| Régression logistique | 0,768 | 0,758 | 0,685 | 0,720 | 0,763 | 0,416 | 0,787 |
| **Gradient boosting (gardé)** | **0,840** | **0,856** | **0,691** | **0,765** | **0,804** | **0,447** | **0,827** |

- L'algorithme est choisi sur la PR-AUC en validation (les 21 jours avant le test).
- Seuil de confiance : meilleur F0.5 en validation, la précision compte plus que le rappel. Sous le seuil, le produit n'est pas proposé : la liste peut être plus courte que `k`, voire vide.
- Precision, rappel et F1 sont mesurés à ce seuil ; les métriques @10 portent sur le classement, sans seuil.
- La date de prédiction du test est celle de la vraie commande suivante. En service elle est estimée (dernière commande + délai habituel), la qualité réelle peut donc être un peu plus basse.

## Recommended for you

870 villageois, classements sans filtre allergènes. La couverture est la part du catalogue proposée au moins une fois.

| Approche | Precision@10 | Recall@10 | NDCG@10 | Couverture |
|---|---|---|---|---|
| Populaire | 0,154 | 0,079 | 0,165 | 1 % |
| Habituel | 0,740 | 0,400 | 0,772 | 71 % |
| Contenu seul | 0,034 | 0,017 | 0,033 | 40 % |
| kNN item-item seul | 0,249 | 0,127 | 0,265 | 41 % |
| Factorisation seule (SVD) | 0,469 | 0,248 | 0,527 | 19 % |
| **Hybride** | **0,783** | **0,426** | **0,810** | 64 % |

- Poids de l'hybride : habitude 0,70, collaboratif 0,10, contenu 0,05, populaire 0,15.
- Le gain vient surtout de l'habitude pondérée par la récence. En validation, la recherche de poids donne 0 au collaboratif et au contenu (NDCG 0,816 contre 0,810). Ils sont gardés pour proposer aussi des produits proches.
- Piste : remplacer le kNN par la factorisation. En validation, à poids égaux, le NDCG ne passe que de 0,8102 à 0,8124. Le kNN est gardé car il permet de citer le produit qui explique la suggestion.

## Similar products

Pas de métrique hors ligne : le catalogue ne dit pas quels produits sont « similaires ».

- Poids : nom 0,35, description 0,20, rayon 0,20, nutrition 0,15, prix 0,10.
- Même catégorie uniquement. Les prix ne sont comparés que sur la même base (kilo, litre ou pièce).
- Sur les 896 produits (10 suggestions chacun) : aucune autre taille du produit demandé, aucun doublon de taille.
- Vérifié à la main : lait entier, spaghetti, shampoing, couches taille 3, eau plate, pain sans gluten, baguette.

## Cold start

Nouveaux villageois simulés par historique masqué. Les 870 villageois testés sont répartis en 5 groupes (tirage fixe). À tour de rôle, un groupe joue les nouveaux : on ne garde que leurs N dernières commandes avant le 11/10/2026, les autres villageois gardant tout leur historique. Classements sans filtre allergènes ; le cold start applique les régimes et les catégories préférées déclarés.

NDCG@10 selon le nombre de commandes visibles :

| Commandes visibles | Populaire (baseline) | Cold start (préférences) | Hybride |
|---|---|---|---|
| 0 | 0,164 | **0,186** | 0,152 |
| 1 | 0,164 | 0,186 | **0,633** |
| 2 | 0,164 | 0,186 | **0,748** |
| 3 | 0,164 | 0,186 | **0,784** |
| 5 | 0,164 | 0,187 | **0,804** |
| 8 | 0,164 | 0,187 | **0,810** |
| 12 | 0,165 | 0,187 | **0,811** |
| 20 | 0,165 | 0,188 | **0,810** |
| Tout | 0,165 | 0,188 | **0,810** |

![Courbe historique masqué](resultats/courbe_historique.png)

Precision@10 et Recall@10 : [resultats/courbe_historique.csv](resultats/courbe_historique.csv).

- Sans aucune commande, les préférences déclarées font mieux que la popularité seule (0,186 contre 0,164), et mieux que l'hybride (0,152).
- Dès la première commande, l'hybride passe nettement devant (0,633 contre 0,186) : le seuil du cold start est donc fixé à 1 commande.
- La qualité de l'hybride plafonne vers 5 à 8 commandes.
