"""Outbox yayımcısı: bekleyen olayları kiracılar arası okur (publisher bayrağı)."""

import logging

from app.core.clock import Clock
from app.infra.database.uow import UnitOfWork

log = logging.getLogger(__name__)


class OutboxPublisher:
    """pending olayları okur, iş kuyruğuna koyar, satırı işaretler."""

    def __init__(self, factory, queue, clock: Clock) -> None:
        self._factory = factory
        self._queue = queue
        self._clock = clock

    def publish(self) -> int:
        now = self._clock.now()
        n = 0
        with UnitOfWork(self._factory, publisher=True) as uow:
            rows = uow.outbox.pending(now)
            claimed = [(r.id, r.type, r.payload, r.tenant_id) for r in rows]
            uow.commit()
        for event_id, kind, payload, tenant_id in claimed:
            try:
                self._queue.enqueue(kind, payload, tenant_id)
            except Exception as exc:
                log.exception("outbox %s kuyruğa konamadı", event_id)
                with UnitOfWork(self._factory, publisher=True) as uow:
                    uow.outbox.mark_retry(event_id, str(exc), now)
                    uow.commit()
                continue
            with UnitOfWork(self._factory, publisher=True) as uow:
                uow.outbox.mark_done(event_id)
                uow.commit()
            n += 1
        return n
