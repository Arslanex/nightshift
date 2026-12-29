from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, DateTime, Index, Integer, String, delete, or_, select
from sqlalchemy.orm import Mapped, mapped_column

from app.infra.database.base import Base, Repository

LEASE = timedelta(minutes=5)  # bu süre dolunca iş, sahibi ölmüş sayılıp yeniden alınır
MAX_ATTEMPTS = 5
KEEP_DONE = timedelta(days=7)


class JobKind(StrEnum):
    """Her türün workers/handlers.py içinde bir karşılığı vardır."""

    PASSWORD_LINK = "password_link"


class Job(Base):
    """İstek dışında yapılacak iş. Asıl değişiklikle aynı transaction'da yazılır.

    Teslim en az bir kezdir: aynı iş ikinci kez gelebilir. `payload` yalnız kimlik taşır.
    """

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_run_at", "status", "run_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending, done, failed
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(100))

    def take(self, now: datetime) -> bool:
        """Deneme, iş başlamadan sayılır: süreci düşüren iş sonsuza kadar yeniden alınmaz."""
        if self.attempts >= MAX_ATTEMPTS:
            self.status, self.locked_until, self.error = "failed", None, self.error or "süreç yarıda kaldı"
            return False
        self.attempts += 1
        self.locked_until = now + LEASE
        return True

    def succeed(self) -> None:
        self.status, self.locked_until, self.error = "done", None, None

    def fail(self, error: str, now: datetime) -> None:
        """Yeniden denenir; bekleme her seferinde uzar (30 sn, 2 dk, 4,5 dk, 8 dk)."""
        self.locked_until, self.error = None, error[:100]
        if self.attempts >= MAX_ATTEMPTS:
            self.status = "failed"
        else:
            self.run_at = now + timedelta(seconds=30 * self.attempts**2)

    def retry(self, now: datetime) -> None:
        self.status, self.attempts, self.run_at = "pending", 0, now


class JobRepository(Repository[Job]):
    model = Job

    async def next_due(self, now: datetime) -> Job | None:
        """Sırası gelen işi kilitler. Başka worker'ın o an baktığı satır atlanır, beklenmez."""
        return await self._s.scalar(
            select(Job)
            .where(Job.status == "pending", Job.run_at <= now, or_(Job.locked_until.is_(None), Job.locked_until <= now))
            .order_by(Job.run_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )

    async def list_failed(self) -> list[Job]:
        return await self.list(Job.status == "failed", order_by=(Job.run_at,))

    async def delete_done(self, now: datetime) -> None:
        await self._s.execute(delete(Job).where(Job.status == "done", Job.run_at <= now - KEEP_DONE))
