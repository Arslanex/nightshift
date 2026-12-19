"""Olay kutusu: belge olarak yazılır; yayımcı pending satırları okur."""

from app.core.events import Event


class OutboxStore:
    """NoSQL outbox: idempotency anahtarı Event.id'dir."""

    def __init__(self, client) -> None:
        self._rows = client.collection("outbox")

    def add(self, event: Event) -> Event:
        if any(getattr(r, "id", None) == event.id for r in self._rows):
            return event
        self._rows.append(event)
        return event

    def pending(self) -> list[Event]:
        return [r for r in self._rows if getattr(r, "status", "pending") == "pending"]

    def mark_done(self, event_id: str) -> None:
        for row in self._rows:
            if row.id == event_id:
                row.status = "done"

    def publish(self) -> int:
        """NoSQL yayımcı: pending olayları olduğu gibi bırakır; worker drain kuyruğu boşaltır."""
        return 0
