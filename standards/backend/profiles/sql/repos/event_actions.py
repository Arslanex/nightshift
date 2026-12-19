from ..models.event_actions import EventAction


class EventActionsRepo:
    """Elle müdahale kaydı: neden boş olamaz."""

    def __init__(self, session) -> None:
        self._session = session

    def insert(self, row: EventAction) -> EventAction:
        if not row.reason.strip():
            raise ValueError("event_actions.reason boş olamaz")
        self._session.add(row)
        self._session.flush()
        return row
