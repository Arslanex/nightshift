from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ids import new_id
from app.domain.tenant import Tenant
from app.infra.database.base import Base, BoundRepository, PlatformRepository

LEASE = timedelta(minutes=5)  # bu süre dolunca iş, sahibi ölmüş sayılıp yeniden alınır
MAX_ATTEMPTS = 5
KEEP_DONE = timedelta(days=7)


class JobKind(StrEnum):
    """Her türün workers/handlers.py içinde bir karşılığı vardır."""

    EMAIL_LINK = "email_link"
    INVITATION = "invitation"


class Job(Base):
    """İstek dışında yapılacak iş. Asıl değişiklikle aynı transaction'da yazılır.

    Teslim en az bir kezdir: aynı iş ikinci kez gelebilir. `payload` yalnız kimlik taşır.
    """

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_run_at", "status", "run_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"))  # boş: kuruma ait olmayan iş
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending, done, failed
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(100))
    dedupe_key: Mapped[str | None] = mapped_column(String(120), unique=True)  # zamanlanmış iş dönem başına bir kez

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


class JobRepository(PlatformRepository[Job]):
    model = Job

    async def next_due(self, now: datetime) -> Job | None:
        """Sırası gelen işi kilitler. Başka worker'ın baktığı satır atlanır; durdurulmuş kurumun işi bekler."""
        active = Job.tenant_id.in_(select(Tenant.id).where(Tenant.status == "active"))
        return await self._s.scalar(
            select(Job)
            .where(Job.status == "pending", Job.run_at <= now, or_(Job.locked_until.is_(None), Job.locked_until <= now))
            .where(or_(Job.tenant_id.is_(None), active))
            .order_by(Job.run_at)
            .limit(1)
            .with_for_update(of=Job, skip_locked=True)
        )

    async def lock(self, job_id: str) -> Job | None:
        return await self._first(Job.id == job_id, for_update=True)

    async def add_scheduled(self, kind: JobKind, tenant_id: str, period: int, now: datetime) -> None:
        """Aynı dönem için ikinci iş yazılmaz; worker yeniden başlasa da iki worker olsa da."""
        row = insert(Job).values(
            id=new_id(), tenant_id=tenant_id, kind=kind, payload={}, status="pending", attempts=0, run_at=now,
            dedupe_key=f"{kind}:{tenant_id}:{period}",
        )
        await self._s.execute(row.on_conflict_do_nothing(index_elements=[Job.dedupe_key]))

    async def list_failed(self) -> list[Job]:
        return await self._list(Job.status == "failed", order_by=(Job.run_at,))

    async def delete_done(self, now: datetime) -> None:
        await self._s.execute(delete(Job).where(Job.status == "done", Job.run_at <= now - KEEP_DONE))


class TenantJobRepository(BoundRepository[Job]):
    """Kurum içindeki use case yalnız iş bırakır; `tenant_id` kapsamdan yazılır."""

    model = Job
