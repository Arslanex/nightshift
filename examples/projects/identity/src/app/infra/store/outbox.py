"""Olay kutusu: belge olarak yazılır; yayımcı pending satırları okur."""


class OutboxStore:
    """Bellek içi outbox: olay kimliği tekrar anahtarıdır."""

    def __init__(self, client) -> None:
        self._rows = client.collections.setdefault("outbox", [])

    def add(self, event) -> object:
        if any(getattr(r, "id", None) == getattr(event, "id", None) for r in self._rows):
            return event
        self._rows.append(event)
        return event

    def pending(self) -> list:
        return [r for r in self._rows if getattr(r, "status", "pending") == "pending"]
