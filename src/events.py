"""Réception des événements du site et des ruptures de stock.

Mock : tout est gardé en mémoire (rien n'est écrit sur disque, rien n'alimente
encore les modèles). Quand le format sera validé avec l'équipe Web, il suffira
de remplacer EventStore par un vrai stockage, sans toucher aux routes.
"""

from datetime import date

from pydantic import BaseModel, Field


class Event(BaseModel):
    villager_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    type: str = Field(min_length=1)   # ex. "achat" ; liste à valider avec l'équipe Web
    date: date


class Rupture(BaseModel):
    product_id: str = Field(min_length=1)
    date: date


class EventStore:
    def __init__(self):
        self.events: list[Event] = []
        self.ruptures: dict[str, date] = {}   # product_id -> date de la dernière rupture

    def add_events(self, events: list[Event]) -> None:
        self.events.extend(events)

    def add_ruptures(self, ruptures: list[Rupture]) -> None:
        for r in ruptures:
            # On garde la rupture la plus récente de chaque produit
            if r.product_id not in self.ruptures or r.date > self.ruptures[r.product_id]:
                self.ruptures[r.product_id] = r.date

    def clear(self) -> None:
        self.events.clear()
        self.ruptures.clear()


store = EventStore()
