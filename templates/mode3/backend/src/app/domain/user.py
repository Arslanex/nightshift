import hashlib
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from app.infra.database.base import Base, PlatformRepository


class User(Base):
    """Kişi. Kuruma ait değildir; kurumdaki yeri ve rolü Membership'tedir.

    Hesap, adrese giden bağlantı açılınca oluşur; bu yüzden her kullanıcının adresi doğrulanmıştır.
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Session(Base):
    """Belirtecin kendisi saklanmaz; veritabanını okuyan kişi oturum açamaz."""

    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"))  # seçili kurum
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def token_hash(token: str) -> str:
    # Belirteç 256 bit rastgeledir; parola gibi yavaş özet gerekmez.
    return hashlib.sha256(token.encode()).hexdigest()


class UserRepository(PlatformRepository[User]):
    model = User

    async def get(self, user_id: str, *, for_update: bool = False) -> User | None:
        return await self._first(User.id == user_id, for_update=for_update)

    async def get_by_email(self, email: str, *, for_update: bool = False) -> User | None:
        return await self._first(User.email == email, for_update=for_update)

    async def add_if_new(self, user: User) -> bool:
        """Adres kayıtlıysa False döner; ihlal yalnız bu adımı geri alır."""
        try:
            async with self._s.begin_nested():
                self._s.add(user)
        except IntegrityError:
            return False
        return True


class SessionRepository(PlatformRepository[Session]):
    model = Session

    async def get_valid(self, hashed: str, now: datetime) -> Session | None:
        return await self._first(Session.token_hash == hashed, Session.expires_at > now)

    async def delete_token(self, hashed: str) -> None:
        await self._s.execute(delete(Session).where(Session.token_hash == hashed))

    async def delete_for_user(self, user_id: str, keep: str | None = None) -> None:
        await self._s.execute(delete(Session).where(Session.user_id == user_id, Session.token_hash != (keep or "")))

    async def delete_expired(self, now: datetime) -> None:
        await self._s.execute(delete(Session).where(Session.expires_at <= now))
