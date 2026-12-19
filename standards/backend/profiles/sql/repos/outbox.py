import json
from datetime import datetime, timedelta

from sqlalchemy import select

from app.core.events import Event

from ..models.outbox import Outbox


class OutboxRepo:
    """Olay kutusu: yalnız ekler ve okur; iş kuralı taşımaz."""

    def __init__(self, session) -> None:
        self._session = session

    def insert(self, row: Outbox) -> Outbox:
        self._session.add(row)
        self._session.flush()
        return row

    def add(self, event: Event) -> Outbox:
        row = Outbox(id=event.id, type=event.type, version=event.version,
                     payload=json.dumps(event.payload), tenant_id=event.tenant_id,
                     status="pending", attempts=0, next_at=event.occurred_at,
                     correlation_id=event.correlation_id, causation_id=event.causation_id)
        return self.insert(row)

    def pending(self, now: datetime) -> list[Outbox]:
        stmt = (select(Outbox).where(Outbox.status == "pending",
                                     (Outbox.next_at.is_(None)) | (Outbox.next_at <= now))
                .order_by(Outbox.id).limit(50).with_for_update(skip_locked=True))
        return list(self._session.scalars(stmt))

    def mark_done(self, event_id: str) -> None:
        row = self._session.get(Outbox, event_id)
        if row is not None:
            row.status = "done"

    def mark_retry(self, event_id: str, error: str, now: datetime) -> None:
        row = self._session.get(Outbox, event_id)
        if row is None:
            return
        row.attempts += 1
        row.last_error = error
        if row.attempts >= 5:
            row.status = "failed"
            return
        row.next_at = now + timedelta(minutes=2 ** (row.attempts - 1))
