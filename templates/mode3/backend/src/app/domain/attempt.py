from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import DateTime, Integer, String, case, delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.infra.database.base import Base, PlatformRepository


@dataclass(frozen=True)
class Limit:
    """Bir anahtar için pencere başına izin verilen deneme."""

    name: str
    count: int
    window: timedelta


LOGIN = Limit("login", 10, timedelta(minutes=15))  # adres başına; kayıtlı olmayan adres de sayılır
PASSWORD = Limit("password", 10, timedelta(minutes=15))  # açık kalmış oturumla şu anki parolayı denemek
LINK = Limit("link", 1, timedelta(minutes=5))  # aynı adrese bundan sık bağlantı gönderilmez
INVITE_ADDRESS = Limit("invite-to", 5, timedelta(days=1))  # davet edilen adres başına, bütün kurumlardan
INVITE_SENDER = Limit("invite-by", 50, timedelta(days=1))  # davet eden kişi başına
TENANT = Limit("tenant", 10, timedelta(days=1))  # kurum açan kişi başına


class TooManyAttempts(AppError):
    code = "too_many_attempts"
    kind = "throttled"
    message = "Çok fazla deneme yapıldı. Bir süre sonra yeniden deneyin."


class Attempt(Base):
    """Kötüye kullanılabilecek işlerin sayacı."""

    __tablename__ = "attempts"

    key: Mapped[str] = mapped_column(String(300), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
    resets_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AttemptRepository(PlatformRepository[Attempt]):
    model = Attempt

    async def register(self, limit: Limit, key: str, now: datetime) -> bool:
        """Denemeyi iş yapılmadan önce, tek sorguda sayar; aynı anda gelen istekler sınırı aşamaz. False: sınır doldu."""
        over = Attempt.resets_at <= now
        row = insert(Attempt).values(key=_key(limit, key), count=1, resets_at=now + limit.window)
        count = await self._s.scalar(
            row.on_conflict_do_update(
                index_elements=[Attempt.key],
                set_={
                    "count": case((over, 1), else_=Attempt.count + 1),
                    "resets_at": case((over, now + limit.window), else_=Attempt.resets_at),
                },
            ).returning(Attempt.count)
        )
        return count <= limit.count

    async def clear(self, limit: Limit, key: str) -> None:
        await self._s.execute(delete(Attempt).where(Attempt.key == _key(limit, key)))

    async def delete_expired(self, now: datetime) -> None:
        await self._s.execute(delete(Attempt).where(Attempt.resets_at <= now))


def _key(limit: Limit, key: str) -> str:
    return f"{limit.name}:{key}"
