from types import TracebackType

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.ports import UnitOfWork
from app.infra.database.repos import SqlDeliveryRepository, SqlIssueRepository, SqlSubscriberRepository


class SqlUnitOfWork(UnitOfWork):
    """Her `async with` yeni bir oturum ve transaction açar; aynı nesne art arda kullanılabilir."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def __aenter__(self) -> "SqlUnitOfWork":
        self._session = self._session_factory()
        self.issues = SqlIssueRepository(self._session)
        self.subscribers = SqlSubscriberRepository(self._session)
        self.deliveries = SqlDeliveryRepository(self._session)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self._session.rollback()  # commit edilmemiş her şey geri alınır
        await self._session.close()

    async def commit(self) -> None:
        await self._session.commit()
