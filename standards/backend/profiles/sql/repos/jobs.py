from datetime import datetime, timedelta

from sqlalchemy import select

from app.core.ids import new_id

from ..models.jobs import Job


class JobsRepo:
    """SKIP LOCKED kuyruk: claim kilitler, done ve fail satırı kapatır."""

    def __init__(self, session) -> None:
        self._session = session

    def insert(self, job: Job) -> Job:
        self._session.add(job)
        self._session.flush()
        return job

    def enqueue(self, kind: str, payload: str, tenant_id: str | None) -> Job:
        return self.insert(Job(id=new_id(), kind=kind, payload=payload, tenant_id=tenant_id, status="pending"))

    def claim(self, now: datetime) -> Job | None:
        stmt = (select(Job).where(Job.status == "pending",
                                  (Job.lease_until.is_(None)) | (Job.lease_until <= now))
                .order_by(Job.id).limit(1).with_for_update(skip_locked=True))
        row = self._session.scalar(stmt)
        if row is None:
            return None
        row.status = "leased"
        row.attempts += 1
        row.lease_until = now + timedelta(minutes=5)
        self._session.flush()
        return row

    def done(self, job_id: str) -> None:
        row = self._session.get(Job, job_id)
        if row is not None:
            row.status = "done"
            row.lease_until = None

    def fail(self, job_id: str, error: str) -> None:
        row = self._session.get(Job, job_id)
        if row is None:
            return
        row.last_error = error
        row.status = "failed" if row.attempts >= 5 else "pending"
        row.lease_until = None
