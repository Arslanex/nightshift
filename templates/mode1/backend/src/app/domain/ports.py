from abc import ABC, abstractmethod
from types import TracebackType

from app.domain.issue import Delivery, Issue
from app.domain.subscriber import Subscriber


class IssueRepository(ABC):
    @abstractmethod
    async def get(self, issue_id: str) -> Issue | None: ...

    @abstractmethod
    async def list_published(self, limit: int, offset: int) -> list[Issue]: ...

    @abstractmethod
    async def save(self, issue: Issue) -> None: ...


class SubscriberRepository(ABC):
    @abstractmethod
    async def get(self, subscriber_id: str) -> Subscriber | None: ...

    @abstractmethod
    async def get_by_email(self, email: str) -> Subscriber | None: ...

    @abstractmethod
    async def get_by_token(self, token: str) -> Subscriber | None: ...

    @abstractmethod
    async def add(self, subscriber: Subscriber) -> None:
        """Adres kayıtlıysa SubscriberEmailTaken fırlatır."""

    @abstractmethod
    async def save(self, subscriber: Subscriber) -> None: ...


class DeliveryRepository(ABC):
    @abstractmethod
    async def create_for_active_subscribers(self, issue_id: str) -> None: ...

    @abstractmethod
    async def list_pending(self, limit: int) -> list[Delivery]: ...

    @abstractmethod
    async def save(self, delivery: Delivery) -> None: ...

    @abstractmethod
    async def delete_pending_for(self, subscriber_id: str) -> None: ...


class UnitOfWork(ABC):
    """`async with uow:` bir transaction açar. commit() çağrılmadan çıkılırsa geri alınır."""

    issues: IssueRepository
    subscribers: SubscriberRepository
    deliveries: DeliveryRepository

    @abstractmethod
    async def __aenter__(self) -> "UnitOfWork": ...

    @abstractmethod
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    @abstractmethod
    async def commit(self) -> None: ...


class Mailer(ABC):
    @abstractmethod
    async def send(self, to: str, subject: str, body: str) -> None: ...
