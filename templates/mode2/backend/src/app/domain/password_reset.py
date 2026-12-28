from datetime import datetime, timedelta

from sqlalchemy import DateTime, String, delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.infra.database.base import Base, Repository

WAIT = timedelta(minutes=5)  # aynı adrese bundan sık bağlantı gönderilmez
VALID_FOR = timedelta(hours=1)


class ResetLinkInvalid(AppError):
    code = "reset_link_invalid"
    kind = "invalid"
    message = "Bağlantı geçersiz veya süresi dolmuş."


class PasswordReset(Base):
    """Adres başına son "parolamı unuttum" isteği. Kayıtlı olmayan adres de yazılır; cevap adresi ele vermez.

    Belirteci worker, e-postayı gönderirken üretir; burada yalnız özeti durur.
    """

    __tablename__ = "password_resets"

    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    id: Mapped[str] = mapped_column(String(32), unique=True)  # her istekte yenilenir; eski iş bir şey bulamaz
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def is_valid(self, now: datetime) -> bool:
        return self.requested_at > now - VALID_FOR


class PasswordResetRepository(Repository[PasswordReset]):
    model = PasswordReset

    async def request(self, email: str, reset_id: str, now: datetime) -> bool:
        """Yeni istek yazar. Az önce istenmişse False döner; aynı anda gelen iki istekten biri yazılır."""
        row = insert(PasswordReset).values(email=email, id=reset_id, requested_at=now)
        written = await self._s.scalar(
            row.on_conflict_do_update(
                index_elements=[PasswordReset.email],
                set_={"id": reset_id, "requested_at": now, "token_hash": None, "sent_at": None},
                where=PasswordReset.requested_at <= now - WAIT,
            ).returning(PasswordReset.id)
        )
        return written is not None

    async def get_by_id(self, reset_id: str) -> PasswordReset | None:
        return await self.first(PasswordReset.id == reset_id)

    async def get_by_token(self, hashed: str) -> PasswordReset | None:
        return await self.first(PasswordReset.token_hash == hashed)

    async def delete_for(self, email: str) -> None:
        await self._s.execute(delete(PasswordReset).where(PasswordReset.email == email))

    async def delete_expired(self, now: datetime) -> None:
        await self._s.execute(delete(PasswordReset).where(PasswordReset.requested_at <= now - VALID_FOR))
