from types import TracebackType

from sqlalchemy import text
from sqlalchemy.exc import DataError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm.exc import StaleDataError

from app.core.errors import InvalidValue, StaleRecord
from app.domain.attempt import AttemptRepository
from app.domain.contact import ContactRepository
from app.domain.job import JobRepository
from app.domain.password_reset import PasswordResetRepository
from app.domain.user import SessionRepository, UserRepository


class UnitOfWork:
    """`async with uow:` yeni bir oturum ve transaction açar; aynı nesne art arda kullanılabilir.

    İçeride okunan kaydın alanı değişirse commit() onu yazar. commit() çağrılmadan çıkılırsa geri alınır.
    """

    users: UserRepository
    sessions: SessionRepository
    attempts: AttemptRepository
    password_resets: PasswordResetRepository
    jobs: JobRepository
    contacts: ContactRepository

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._open = False

    async def __aenter__(self) -> "UnitOfWork":
        if self._open:
            raise RuntimeError("UnitOfWork zaten açık; iç içe `async with uow` ilk oturumu ezer")
        self._open = True
        self._session = self._session_factory()
        self.users = UserRepository(self._session)
        self.sessions = SessionRepository(self._session)
        self.attempts = AttemptRepository(self._session)
        self.password_resets = PasswordResetRepository(self._session)
        self.jobs = JobRepository(self._session)
        self.contacts = ContactRepository(self._session)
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
        if isinstance(exc, StaleDataError):  # okunan kayıt yeniden okunurken değişmiş
            raise StaleRecord() from exc

    async def ping(self) -> None:
        await self._session.execute(text("SELECT 1"))

    async def commit(self) -> None:
        try:
            await self._session.commit()
        except StaleDataError as exc:  # okuma ile yazma arasında başkası kaydetti
            raise StaleRecord() from exc
