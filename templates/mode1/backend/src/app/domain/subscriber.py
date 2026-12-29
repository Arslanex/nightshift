from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from app.infra.database.base import Base, Repository


class SubscriberStatus(StrEnum):
    ACTIVE = "active"
    UNSUBSCRIBED = "unsubscribed"


class Subscriber(Base):
    """Kuralı yok: durum değişikliği hiçbir koşula bağlı değil. O yüzden metodu da yok."""

    __tablename__ = "subscribers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    status: Mapped[str] = mapped_column(String(16))
    unsubscribe_token: Mapped[str] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SubscriberRepository(Repository[Subscriber]):
    model = Subscriber

    async def get_by_email(self, email: str) -> Subscriber | None:
        return await self.first(Subscriber.email == email)

    async def get_by_token(self, token: str) -> Subscriber | None:
        return await self.first(Subscriber.unsubscribe_token == token)

    async def add_if_new(self, subscriber: Subscriber) -> bool:
        """Adres kayıtlıysa False döner; ihlal yalnız bu adımı geri alır."""
        try:
            async with self._s.begin_nested():
                self._s.add(subscriber)
        except IntegrityError:
            return False
        return True
