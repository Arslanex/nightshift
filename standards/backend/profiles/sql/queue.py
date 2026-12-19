"""Süreç ömürlü kuyruk: worker Container üzerinden kullanır, infra import etmez."""

from app.core.clock import Clock
from app.infra.database.uow import UnitOfWork


class JobQueue:
    """SQL kuyruk: claim kiracılar arasıdır (publisher bayrağı), iş kiracıyı taşır."""

    def __init__(self, factory, clock: Clock) -> None:
        self._factory = factory
        self._clock = clock

    def enqueue(self, kind: str, payload: str, tenant_id: str | None) -> str:
        with UnitOfWork(self._factory, tenant_id) as uow:
            row = uow.jobs.enqueue(kind, payload, tenant_id)
            uow.commit()
            return row.id

    def claim(self) -> dict | None:
        with UnitOfWork(self._factory, publisher=True) as uow:
            row = uow.jobs.claim(self._clock.now())
            if row is None:
                return None
            job = {"id": row.id, "kind": row.kind, "payload": row.payload, "tenant_id": row.tenant_id}
            uow.commit()
            return job

    def done(self, job_id: str) -> None:
        with UnitOfWork(self._factory, publisher=True) as uow:
            uow.jobs.done(job_id)
            uow.commit()

    def fail(self, job_id: str) -> None:
        with UnitOfWork(self._factory, publisher=True) as uow:
            uow.jobs.fail(job_id, "failed")
            uow.commit()
