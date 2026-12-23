from sqlalchemy import delete, insert, literal, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.issue import Delivery, DeliveryStatus, Issue, IssueStatus
from app.domain.ports import DeliveryRepository, IssueRepository, SubscriberRepository
from app.domain.subscriber import Subscriber, SubscriberEmailTaken, SubscriberStatus
from app.infra.database.models import DeliveryRow, IssueRow, SubscriberRow


class SqlIssueRepository(IssueRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, issue_id: str) -> Issue | None:
        row = await self._s.get(IssueRow, issue_id)
        return row.to_domain() if row else None

    async def list_published(self, limit: int, offset: int) -> list[Issue]:
        rows = await self._s.scalars(
            select(IssueRow)
            .where(IssueRow.status == IssueStatus.PUBLISHED.value)
            .order_by(IssueRow.published_at.desc(), IssueRow.id)
            .limit(limit)
            .offset(offset)
        )
        return [r.to_domain() for r in rows]

    async def save(self, issue: Issue) -> None:
        await self._s.merge(IssueRow.from_domain(issue))


class SqlSubscriberRepository(SubscriberRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, subscriber_id: str) -> Subscriber | None:
        row = await self._s.get(SubscriberRow, subscriber_id)
        return row.to_domain() if row else None

    async def get_by_email(self, email: str) -> Subscriber | None:
        row = await self._s.scalar(select(SubscriberRow).where(SubscriberRow.email == email))
        return row.to_domain() if row else None

    async def get_by_token(self, token: str) -> Subscriber | None:
        row = await self._s.scalar(select(SubscriberRow).where(SubscriberRow.unsubscribe_token == token))
        return row.to_domain() if row else None

    async def add(self, subscriber: Subscriber) -> None:
        try:
            async with self._s.begin_nested():  # ihlal yalnız bu adımı geri alır
                self._s.add(SubscriberRow.from_domain(subscriber))
        except IntegrityError as exc:
            raise SubscriberEmailTaken() from exc

    async def save(self, subscriber: Subscriber) -> None:
        await self._s.merge(SubscriberRow.from_domain(subscriber))


class SqlDeliveryRepository(DeliveryRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def create_for_active_subscribers(self, issue_id: str) -> None:
        await self._s.execute(
            insert(DeliveryRow).from_select(
                ["issue_id", "subscriber_id", "status"],
                select(literal(issue_id), SubscriberRow.id, literal(DeliveryStatus.PENDING.value)).where(
                    SubscriberRow.status == SubscriberStatus.ACTIVE.value
                ),
            )
        )

    async def list_pending(self, limit: int) -> list[Delivery]:
        rows = await self._s.scalars(
            select(DeliveryRow)
            .where(DeliveryRow.status == DeliveryStatus.PENDING.value)
            .order_by(DeliveryRow.issue_id, DeliveryRow.subscriber_id)
            .limit(limit)
        )
        return [r.to_domain() for r in rows]

    async def save(self, delivery: Delivery) -> None:
        await self._s.merge(DeliveryRow.from_domain(delivery))

    async def delete_pending_for(self, subscriber_id: str) -> None:
        await self._s.execute(
            delete(DeliveryRow).where(
                DeliveryRow.subscriber_id == subscriber_id,
                DeliveryRow.status == DeliveryStatus.PENDING.value,
            )
        )
