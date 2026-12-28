from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import DateTime, String, delete
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.infra.database.base import Base, PlatformRepository

VALID_FOR = timedelta(hours=1)


class LinkInvalid(AppError):
    code = "link_invalid"
    kind = "invalid"
    message = "Bağlantı geçersiz veya süresi dolmuş."


class LinkPurpose(StrEnum):
    SIGNUP = "signup"
    PASSWORD = "password"


class EmailLink(Base):
    """Adresin sahibi olduğunu kanıtlayan bağlantı: hesap açma veya parola yenileme.

    Her istek yazılır, adres kayıtlı olsa da olmasa da; cevap adresi ele vermez.
    Belirteci worker, e-postayı gönderirken üretir; burada yalnız özeti durur.
    Yeni istek öncekini geçersiz kılmaz; yoksa başkası, adresi yazarak elinizdeki bağlantıyı düşürebilirdi.
    Biri kullanılınca hepsi silinir.
    """

    __tablename__ = "email_links"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    purpose: Mapped[str] = mapped_column(String(16))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def is_valid(self, now: datetime) -> bool:
        return self.requested_at > now - VALID_FOR


class EmailLinkRepository(PlatformRepository[EmailLink]):
    model = EmailLink

    async def get_by_id(self, link_id: str) -> EmailLink | None:
        return await self._first(EmailLink.id == link_id)

    async def get_by_token(self, hashed: str, purpose: LinkPurpose) -> EmailLink | None:
        return await self._first(EmailLink.token_hash == hashed, EmailLink.purpose == purpose)

    async def delete_for(self, email: str) -> None:
        await self._s.execute(delete(EmailLink).where(EmailLink.email == email))

    async def delete_expired(self, now: datetime) -> None:
        await self._s.execute(delete(EmailLink).where(EmailLink.requested_at <= now - VALID_FOR))
