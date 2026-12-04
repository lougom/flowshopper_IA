"""Ce que la reco sait sur les villageois, au-delà des CSV : événements, profils,
stock en direct, produits ignorés, villageois effacés (contrat, sections 4 et 6).

Tout est gardé en mémoire (mock) : rien n'est écrit sur disque et les événements
ne réentraînent pas encore les modèles. Pour passer à un vrai stockage, il suffit
de remplacer Store, sans toucher aux routes.
"""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import AliasChoices, BaseModel, Field, ValidationError

# Fichier où l'on garde la liste des villageois effacés (RGPD)
FICHIER_EFFACES = Path(os.environ.get("RECO_ERASED_FILE", "effaces.json"))

# Au plus 100 événements par requête (contrat, section 4)
MAX_LOT = 100

# Un événement de plus de 7 jours, ou à plus de 5 minutes dans le futur, est rejeté
AGE_MAX = timedelta(days=7)
AVANCE_MAX = timedelta(minutes=5)

# type -> (finalité, champs obligatoires du payload)
TYPES = {
    # Envoyés à la reco
    "product_viewed": ("personalization", ["productId", "source"]),
    "search_performed": ("personalization", ["query", "resultCount", "reordered"]),
    "search_result_clicked": ("personalization", ["query", "productId", "position"]),
    "cart_item_added": ("personalization", ["productId", "quantity", "addedFrom"]),
    "cart_item_removed": ("personalization", ["productId", "quantity"]),
    "recommendation_dismissed": ("personalization", ["feature", "requestId", "productId"]),
    "order_paid": ("personalization", ["orderId", "items", "totalBells"]),
    # Gardés par le site : ils n'arrivent jamais jusqu'ici
    "page_viewed": ("analytics", ["page"]),
    "recommendation_shown": ("analytics", ["feature", "requestId", "productIds"]),
    "recommendation_clicked": ("analytics", ["feature", "requestId", "productId", "position"]),
    "recommendation_added": ("analytics", ["feature", "requestId", "productId"]),
    "recommendation_dismissed_stat": ("analytics", ["feature", "requestId"]),
    "feature_used": ("analytics", ["name"]),
}

# Feature du site -> route de la reco, pour appliquer « Ignorer »
FEATURE_ROUTES = {
    "trending": ["popular", "usual"],
    "dont_forget": ["buy-again"],
    "similar": ["similar"],
    "for_you": ["for-you"],
    "search_reorder": ["search-reorder"],
    "cold_start": ["cold-start", "for-you"],
}


class Evenement(BaseModel):
    id: str = Field(min_length=1)
    type: str
    purpose: str
    occurredAt: datetime
    villagerId: str | None
    sessionId: str = Field(min_length=1)
    simulated: bool
    payload: dict


class Lot(BaseModel):
    events: list[dict] = Field(max_length=MAX_LOT)


class Profil(BaseModel):
    diets: list[str] = []
    allergens: list[str] = []
    favoriteCategories: list[str] = []
    suggestionCount: int = Field(5, ge=3, le=5)
    source: str
    updatedAt: datetime


class Recherche(BaseModel):
    # Le site envoie du snake_case (contrat, section 5) ; l'ancienne écriture reste acceptée
    villagerId: str | None = Field(None, validation_alias=AliasChoices("villager_id", "villagerId"))
    query: str = Field(min_length=1)
    productIds: list[str] = Field(
        max_length=100, validation_alias=AliasChoices("product_ids", "productIds"))


class Disponibilite(BaseModel):
    available: bool
    stock: int = Field(ge=0)
    updatedAt: datetime


class Store:
    """Mémoire de la reco. Tout est dans des dictionnaires et des ensembles : simple à remplacer."""

    def __init__(self, fichier: Path | None = None):
        self.fichier = fichier
        self.clear()
        # Les effacements survivent à un redémarrage : sinon le villageois reviendrait par le CSV
        if fichier is not None and fichier.exists():
            self.effaces = set(json.loads(fichier.read_text(encoding="utf-8")))

    def _sauver_effaces(self) -> None:
        if self.fichier is not None:
            self.fichier.write_text(json.dumps(sorted(self.effaces)), encoding="utf-8")

    def clear(self) -> None:
        # Vide la mémoire seulement, le fichier n'est pas touché
        self.events: list[Evenement] = []
        self.ids_vus: set[str] = set()                       # pour ignorer les doublons
        self.profils: dict[str, Profil] = {}                 # villageois -> profil reçu
        self.indisponibles: dict[str, datetime] = {}         # produit -> date de la rupture
        self.ignores: dict[tuple[str, str], set[str]] = {}   # (villageois, feature) -> produits
        self.effaces: set[str] = set()

    # --- Stock en direct ---

    def set_disponibilite(self, product_id: str, dispo: Disponibilite) -> None:
        derniere = self.indisponibles.get(product_id)
        # Messages dans le désordre : un message plus ancien que le dernier connu est ignoré
        if derniere is not None and dispo.updatedAt < derniere:
            return
        if dispo.available:
            self.indisponibles.pop(product_id, None)
        else:
            self.indisponibles[product_id] = dispo.updatedAt

    # --- Profils ---

    def set_profil(self, villager_id: str, profil: Profil) -> None:
        self.profils[villager_id] = profil
        self.effaces.discard(villager_id)   # un villageois qui se réinscrit n'est plus effacé
        self._sauver_effaces()

    def retirer_profil(self, villager_id: str) -> None:
        # Consentement retiré : on oublie préférences et événements, l'identifiant reste valide
        self.profils.pop(villager_id, None)
        self._oublier_evenements(villager_id)

    def effacer(self, villager_id: str) -> None:
        # Effacement RGPD : comme retirer_profil, et on ignore aussi son historique CSV
        self.retirer_profil(villager_id)
        self.effaces.add(villager_id)
        self._sauver_effaces()

    def _oublier_evenements(self, villager_id: str) -> None:
        self.events = [e for e in self.events if e.villagerId != villager_id]
        # On reconstruit le dictionnaire sans les clés (villageois, feature) de ce villageois
        self.ignores = {cle: p for cle, p in self.ignores.items() if cle[0] != villager_id}

    # --- Événements ---

    def enregistrer(self, e: Evenement) -> None:
        self.ids_vus.add(e.id)
        self.events.append(e)
        # « Ignorer » : on retient le produit pour ce villageois et cette feature
        if e.type == "recommendation_dismissed" and e.villagerId:
            cle = (e.villagerId, e.payload["feature"])
            self.ignores.setdefault(cle, set()).add(e.payload["productId"])

    def exclusions(self, villager_id: str | None, route: str) -> set[str]:
        """Produits à ne pas proposer : en rupture, ou ignorés par ce villageois pour cette route."""
        exclus = set(self.indisponibles)
        if villager_id is not None:
            for feature, routes in FEATURE_ROUTES.items():
                if route in routes:
                    # |= ajoute les éléments d'un ensemble à un autre
                    exclus |= self.ignores.get((str(villager_id), feature), set())
        return exclus


store = Store(FICHIER_EFFACES)


# --- Validation d'un événement ---
# Chaque contrôle renvoie la raison de rejet, ou None si tout va bien.

def produits_de(e: Evenement) -> list:
    # Tous les produits cités par un événement (order_paid en cite plusieurs)
    if e.type == "order_paid":
        items = e.payload["items"]
        return [i.get("productId") for i in items] if isinstance(items, list) else [None]
    return [e.payload["productId"]] if "productId" in e.payload else []


def controler_forme(e: Evenement) -> str | None:
    finalite, champs_requis = TYPES[e.type]
    # La finalité est fixée par le type, et le payload doit avoir ses champs
    if e.purpose != finalite or any(c not in e.payload for c in champs_requis):
        return "invalid_schema"
    return None


def controler_consentement(e: Evenement) -> str | None:
    # Les statistiques restent chez le site : si l'une arrive ici, c'est une erreur d'envoi
    if TYPES[e.type][0] != "personalization":
        return "consent_missing"
    # Sans villageois (consentement refusé), seul order_paid est accepté
    if e.villagerId is None and e.type != "order_paid":
        return "consent_missing"
    return None


def controler_date(e: Evenement, maintenant: datetime) -> str | None:
    # Une date sans fuseau est supposée UTC
    quand = e.occurredAt if e.occurredAt.tzinfo else e.occurredAt.replace(tzinfo=UTC)
    if maintenant - quand > AGE_MAX or quand - maintenant > AVANCE_MAX:
        return "too_old"
    return None


def controler_villageois(e: Evenement, villageois: set[str]) -> str | None:
    if e.villagerId is None:
        return None
    # Connu = dans le CSV ou inscrit par PUT, et pas effacé depuis
    connu = e.villagerId in villageois or e.villagerId in store.profils
    if not connu or e.villagerId in store.effaces:
        return "unknown_villager"
    return None


def controler_produits(e: Evenement, produits: set[str]) -> str | None:
    if any(pid not in produits for pid in produits_de(e)):
        return "unknown_product"
    return None


def lire(brut) -> tuple[Evenement | None, str | None]:
    """Transforme un événement reçu en Evenement, ou donne la raison du rejet."""
    try:
        # **brut transforme le dictionnaire reçu en arguments ; Pydantic vérifie les types
        e = Evenement(**brut)
    except (ValidationError, TypeError):
        # Un type absent du catalogue est signalé comme tel, même si le reste est cassé
        type_recu = brut.get("type") if isinstance(brut, dict) else None
        return None, "unknown_type" if type_recu and type_recu not in TYPES else "invalid_schema"
    if e.type not in TYPES:
        return None, "unknown_type"
    return e, None


def valider(brut, produits: set[str], villageois: set[str],
            maintenant: datetime) -> tuple[Evenement | None, str | None]:
    """Renvoie (événement, None) s'il est accepté, sinon (None, raison de rejet)."""
    e, raison = lire(brut)
    if raison:
        return None, raison

    # Dans l'ordre : le premier contrôle qui échoue donne la raison renvoyée
    # lambda : le contrôle n'est pas lancé tout de suite, seulement dans la boucle
    controles = (
        lambda: controler_forme(e),
        lambda: controler_consentement(e),
        lambda: controler_date(e, maintenant),
        lambda: controler_villageois(e, villageois),
        lambda: controler_produits(e, produits),
    )
    for controle in controles:
        raison = controle()
        if raison:
            return None, raison
    return e, None


def recevoir(brut: list, produits: set[str], villageois: set[str],
             maintenant: datetime | None = None) -> dict:
    """Traite un lot : renvoie {accepted, rejected} comme le contrat (section 4)."""
    maintenant = maintenant or datetime.now(UTC)
    acceptes, rejetes = 0, []

    for brut_e in brut:
        ident = brut_e.get("id") if isinstance(brut_e, dict) else None

        # Idempotent : un id déjà reçu est ignoré sans erreur, et compte comme accepté
        if isinstance(ident, str) and ident in store.ids_vus:
            acceptes += 1
            continue

        e, raison = valider(brut_e, produits, villageois, maintenant)
        if raison:
            rejetes.append({"id": ident, "reason": raison})
        else:
            store.enregistrer(e)
            acceptes += 1

    return {"accepted": acceptes, "rejected": rejetes}
