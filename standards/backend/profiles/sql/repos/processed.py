from datetime import datetime

from sqlalchemy.exc import IntegrityError

from ..models.processed_events import ProcessedEvent


class ProcessedRepo:
    """Tüketici tekrarı: tekil anahtara çarpınca False döner."""

    def __init__(self, session) -> None:
        self._session = session

    def insert(self, row: ProcessedEvent) -> ProcessedEvent:
        self._session.add(row)
        self._session.flush()
        return row

    def try_add(self, event_id: str, consumer: str, tenant_id: str | None, at: datetime) -> bool:
        try:
            with self._session.begin_nested():
                self.insert(ProcessedEvent(event_id=event_id, consumer=consumer, tenant_id=tenant_id, processed_at=at))
            return True
        except IntegrityError:
            return False
