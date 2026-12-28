from datetime import datetime, timedelta

from sqlalchemy import DateTime, Integer, String, case, delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.infra.database.base import Base, PlatformRepository

MAX_ATTEMPTS = 10
WINDOW = timedelta(minutes=15)


class TooManyAttempts(AppError):
    code = "too_many_attempts"
    kind = "throttled"
    message = "Çok fazla deneme yapıldı. 15 dakika sonra yeniden deneyin."


class LoginAttempt(Base):
    """Adres başına deneme sayacı. Kayıtlı olmayan adres de sayılır; cevap adresi ele vermez."""

    __tablename__ = "login_attempts"

    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    def ensure_allowed(self) -> None:
        if self.count > MAX_ATTEMPTS:
            raise TooManyAttempts()


class LoginAttemptRepository(PlatformRepository[LoginAttempt]):
    model = LoginAttempt

    async def register(self, email: str, now: datetime) -> LoginAttempt:
        """Denemeyi parola bakılmadan önce, tek sorguda sayar; aynı anda gelen istekler sınırı aşamaz."""
        fresh = LoginAttempt.started_at <= now - WINDOW
        row = insert(LoginAttempt).values(email=email, count=1, started_at=now)
        result = await self._s.scalars(
            row.on_conflict_do_update(
                index_elements=[LoginAttempt.email],
                set_={
                    "count": case((fresh, 1), else_=LoginAttempt.count + 1),
                    "started_at": case((fresh, now), else_=LoginAttempt.started_at),
                },
            ).returning(LoginAttempt)
        )
        return result.one()

    async def clear(self, email: str) -> None:
        await self._s.execute(delete(LoginAttempt).where(LoginAttempt.email == email))

    async def delete_expired(self, now: datetime) -> None:
        await self._s.execute(delete(LoginAttempt).where(LoginAttempt.started_at <= now - WINDOW))
