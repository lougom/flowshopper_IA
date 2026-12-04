"""Mock du site : envoie à la reco un lot d'événements au format du contrat (section 4).

Lancer la reco (uv run python main.py), puis dans un autre terminal :
    uv run python -m mocks.site_mock
L'adresse de la reco vient de RECO_API_URL (http://127.0.0.1:8000 par défaut).
"""

import json
import os
import urllib.request
from datetime import UTC, datetime
from uuid import uuid4


def evenement(type_, payload, villager_id="V-0001"):
    # L'enveloppe commune à tous les événements
    return {
        "id": str(uuid4()),
        "type": type_,
        "purpose": "personalization",
        "occurredAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "villagerId": villager_id,
        "sessionId": str(uuid4()),
        "simulated": True,
        "payload": payload,
    }


def lot():
    """Un exemple de chaque type d'événement envoyé à la reco."""
    produit = "FS-0001"
    return [
        evenement("product_viewed", {"productId": produit, "source": "catalog"}),
        evenement("search_performed", {"query": "pain", "resultCount": 12, "reordered": True}),
        evenement("search_result_clicked", {"query": "pain", "productId": produit, "position": 1}),
        evenement("cart_item_added", {"productId": produit, "quantity": 1, "addedFrom": "manual"}),
        evenement("cart_item_removed", {"productId": produit, "quantity": 1}),
        evenement("recommendation_dismissed",
                  {"feature": "for_you", "requestId": str(uuid4()), "productId": produit}),
        evenement("order_paid", {
            "orderId": f"O-S-{uuid4()}",
            "items": [{"productId": produit, "quantity": 2, "unitPriceBells": 173}],
            "totalBells": 346,
        }),
    ]


def main():
    url = os.environ.get("RECO_API_URL", "http://127.0.0.1:8000") + "/events"
    requete = urllib.request.Request(
        url,
        data=json.dumps({"events": lot()}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(requete, timeout=2) as reponse:
        print(reponse.status, reponse.read().decode())


if __name__ == "__main__":
    main()
