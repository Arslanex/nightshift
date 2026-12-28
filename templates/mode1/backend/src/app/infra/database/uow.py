from types import TracebackType

from sqlalchemy import text
from sqlalchemy.exc import DataError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import InvalidValue
from app.domain.delivery import DeliveryRepository
from app.domain.issue import IssueRepository
from app.domain.subscriber import SubscriberRepository


class UnitOfWork:
    """`async with uow:` yeni bir oturum ve transaction açar; aynı nesne art arda kullanılabilir.

    İçeride okunan kaydın alanı değişirse commit() onu yazar. commit() çağrılmadan çıkılırsa geri alınır.
    """

    issues: IssueRepository
    subscribers: SubscriberRepository
    deliveries: DeliveryRepository

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._open = False

    async def __aenter__(self) -> "UnitOfWork":
        if self._open:
            raise RuntimeError("UnitOfWork zaten açık; iç içe `async with uow` ilk oturumu ezer")
        self._open = True
        self._session = self._session_factory()
        self.issues = IssueRepository(self._session)
        self.subscribers = SubscriberRepository(self._session)
        self.deliveries = DeliveryRepository(self._session)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        # close() commit edilmemiş her şeyi geri alır. Ayrıca rollback() çağrılmaz:
        # o, okunmuş kayıtların alanlarını boşaltır ve blok dışında Out'a çevrilemezler.
        # Oturumun kendi çıkışı kullanılır: istek iptal edilse de kapanış tamamlanır, bağlantı havuza döner.
        try:
            await self._session.__aexit__(exc_type, exc, tb)
        finally:
            self._open = False
        if isinstance(exc, DataError):  # NUL karakteri, aşırı büyük sayı: suç gönderendedir
            raise InvalidValue() from exc

    async def ping(self) -> None:
        await self._session.execute(text("SELECT 1"))

    async def commit(self) -> None:
        await self._session.commit()
