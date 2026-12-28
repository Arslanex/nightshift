from types import TracebackType
from typing import Self

from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm.exc import StaleDataError

from app.core.errors import InvalidValue, StaleRecord
from app.domain.attempt import AttemptRepository
from app.domain.contact import ContactRepository
from app.domain.email_link import EmailLinkRepository
from app.domain.job import JobRepository, TenantJobRepository
from app.domain.membership import (
    InvitationRepository,
    MemberRepository,
    MembershipRepository,
    TenantInvitationRepository,
)
from app.domain.tenant import CurrentTenantRepository, TenantRepository
from app.domain.user import SessionRepository, UserRepository


class _Transaction:
    """`async with uow:` yeni bir oturum ve transaction açar; aynı nesne art arda kullanılabilir.

    İçeride okunan kaydın alanı değişirse commit() onu yazar. commit() çağrılmadan çıkılırsa geri alınır.
    commit()'ten sonra aynı blokta sorgu yazılmaz: kurum kapsamı o transaction ile biter, sonuç boş döner.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._open = False

    async def __aenter__(self) -> Self:
        if self._open:
            raise RuntimeError("UnitOfWork zaten açık; iç içe `async with uow` ilk oturumu ezer")
        self._open = True
        self._session = self._session_factory()
        try:
            await self._start()
        except BaseException as exc:
            await self.__aexit__(type(exc), exc, exc.__traceback__)
            raise
        return self

    async def _start(self) -> None:
        raise NotImplementedError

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

    async def flush(self) -> None:
        """Eklenenleri transaction'ı bitirmeden yazar; sonraki kayıt onları göstersin diye."""
        await self._session.flush()

    async def ping(self) -> None:
        await self._session.execute(text("SELECT 1"))

    async def commit(self) -> None:
        try:
            await self._session.commit()
        except StaleDataError as exc:  # okuma ile yazma arasında başkası kaydetti
            raise StaleRecord() from exc
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) == "23503":  # gösterilen kayıt bu sırada silinmiş
                raise StaleRecord() from exc
            raise


class UnitOfWork(_Transaction):
    """Tek kurumun kapsamı. Kurumu kapı verir; servis seçemez."""

    contacts: ContactRepository
    # Platform tabloları, bu kuruma bağlı olarak:
    tenant: CurrentTenantRepository
    members: MemberRepository
    invitations: TenantInvitationRepository
    jobs: TenantJobRepository
    attempts: AttemptRepository  # kurumdan bağımsız sayaç: aynı adrese her kurumdan gelen davet birlikte sayılır

    def __init__(self, session_factory: async_sessionmaker[AsyncSession], tenant_id: str) -> None:
        super().__init__(session_factory)
        self._tenant_id = tenant_id

    async def _start(self) -> None:
        # Ayarın yazıldığı tek yer. `true`: yalnız bu transaction'da geçerlidir, havuzdaki bağlantıyla taşınmaz.
        await self._session.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"), {"tenant_id": self._tenant_id}
        )
        self.contacts = ContactRepository(self._session)
        self.tenant = CurrentTenantRepository(self._session, self._tenant_id)
        self.members = MemberRepository(self._session, self._tenant_id)
        self.invitations = TenantInvitationRepository(self._session, self._tenant_id)
        self.jobs = TenantJobRepository(self._session, self._tenant_id)
        self.attempts = AttemptRepository(self._session)


class PlatformUnitOfWork(_Transaction):
    """Kurum bilinmeden çalışan az sayıda iş için. Kurum tablolarının deposunu taşımaz."""

    users: UserRepository
    sessions: SessionRepository
    attempts: AttemptRepository
    email_links: EmailLinkRepository
    tenants: TenantRepository
    memberships: MembershipRepository
    invitations: InvitationRepository
    jobs: JobRepository

    async def _start(self) -> None:
        self.users = UserRepository(self._session)
        self.sessions = SessionRepository(self._session)
        self.attempts = AttemptRepository(self._session)
        self.email_links = EmailLinkRepository(self._session)
        self.tenants = TenantRepository(self._session)
        self.memberships = MembershipRepository(self._session)
        self.invitations = InvitationRepository(self._session)
        self.jobs = JobRepository(self._session)
