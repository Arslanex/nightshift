from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Index, String, delete, insert, literal, or_, select, text, update
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.issue import Issue
from app.domain.subscriber import Subscriber, SubscriberStatus
from app.infra.database.base import Base, Repository


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"


class Delivery(Base):
    """Gönderim kuyruğunun satırı. Ürün kuralı taşımaz."""

    __tablename__ = "deliveries"
    __table_args__ = (Index("deliveries_pending_idx", "status", postgresql_where=text("status = 'pending'")),)

    issue_id: Mapped[str] = mapped_column(ForeignKey("issues.id"), primary_key=True)
    subscriber_id: Mapped[str] = mapped_column(ForeignKey("subscribers.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # bir gönderici üstlendi


class DeliveryRepository(Repository[Delivery]):
    model = Delivery

    async def create_for_active_subscribers(self, issue_id: str) -> None:
        await self._s.execute(
            insert(Delivery).from_select(
                ["issue_id", "subscriber_id", "status"],
                select(literal(issue_id), Subscriber.id, literal(DeliveryStatus.PENDING.value)).where(
                    Subscriber.status == SubscriberStatus.ACTIVE
                ),
            )
        )

    async def claim(
        self, now: datetime, limit: int, lease: timedelta = timedelta(minutes=10)
    ) -> list[tuple[Issue, Subscriber]]:
        """Bekleyen satırları üstlenir. Başkasının kilitlediği veya üstlendiği satır atlanır;
        süreç çökerse sahiplik `lease` sonunda düşer."""
        rows = await self._s.execute(
            select(Delivery, Issue, Subscriber)
            .join(Issue, Issue.id == Delivery.issue_id)
            .join(Subscriber, Subscriber.id == Delivery.subscriber_id)
            .where(
                Delivery.status == DeliveryStatus.PENDING,
                Subscriber.status == SubscriberStatus.ACTIVE,
                or_(Delivery.claimed_at.is_(None), Delivery.claimed_at < now - lease),
            )
            .order_by(Delivery.issue_id, Delivery.subscriber_id)
            .limit(limit)
            .with_for_update(of=Delivery, skip_locked=True)
        )
        claimed = []
        for delivery, issue, subscriber in rows:
            delivery.claimed_at = now
            claimed.append((issue, subscriber))
        return claimed

    async def release(self, issue_id: str, subscriber_id: str) -> None:
        await self._s.execute(
            update(Delivery)
            .where(Delivery.issue_id == issue_id, Delivery.subscriber_id == subscriber_id)
            .values(claimed_at=None)
        )

    async def mark_sent(self, issue_id: str, subscriber_id: str, now: datetime) -> None:
        await self._s.execute(
            update(Delivery)
            .where(
                Delivery.issue_id == issue_id,
                Delivery.subscriber_id == subscriber_id,
                Delivery.status == DeliveryStatus.PENDING,
            )
            .values(status=DeliveryStatus.SENT.value, sent_at=now)
        )

    async def delete_pending_for(self, subscriber_id: str) -> None:
        await self._s.execute(
            delete(Delivery).where(
                Delivery.subscriber_id == subscriber_id,
                Delivery.status == DeliveryStatus.PENDING,
            )
        )
