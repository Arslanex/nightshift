import hashlib
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Integer, String, and_, delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.infra.database.base import Base, Repository


class UserNotFound(AppError):
    code = "user_not_found"
    kind = "not_found"
    message = "Kullanıcı bulunamadı."


class Role(StrEnum):
    SALES = "sales"
    MANAGER = "manager"
    ADMIN = "admin"


class LastAdmin(AppError):
    code = "last_admin"
    kind = "conflict"
    message = "Son etkin yönetici kaldırılamaz."


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(16))
    active: Mapped[bool]
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer)

    __mapper_args__ = {"version_id_col": version}

    def change_role(self, role: Role, other_admins: int) -> None:
        if role != Role.ADMIN:
            self._ensure_admin_remains(other_admins)
        self.role = role

    def deactivate(self, other_admins: int) -> None:
        self._ensure_admin_remains(other_admins)
        self.active = False

    def _ensure_admin_remains(self, other_admins: int) -> None:
        if self.active and self.role == Role.ADMIN and other_admins == 0:
            raise LastAdmin()


class Session(Base):
    """Belirtecin kendisi saklanmaz; veritabanını okuyan kişi oturum açamaz."""

    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def token_hash(token: str) -> str:
    # Belirteç 256 bit rastgeledir; parola gibi yavaş özet gerekmez.
    return hashlib.sha256(token.encode()).hexdigest()


class UserRepository(Repository[User]):
    model = User

    async def get_by_email(self, email: str) -> User | None:
        return await self.first(User.email == email)

    async def lock_by_email(self, email: str) -> User | None:
        """Kilit ilk okumada alınır; önce okuyup sonra kilitlemek araya giren değişikliği sürüm çakışması yapardı."""
        return await self._s.scalar(select(User).where(User.email == email).with_for_update())

    async def list_page(self, limit: int, offset: int) -> list[User]:
        return await self.list(order_by=(User.email,), limit=limit, offset=offset)

    async def lock_admins_and(self, user_id: str | None) -> list[User]:
        """Etkin yöneticileri ve değiştirilecek kullanıcıyı kilitler; iki yönetici aynı anda birbirini kaldıramaz.

        Hepsi tek sorguda ve kimlik sırasıyla kilitlenir; ayrı ayrı kilitleyen iki istek birbirini bekleyip kalırdı.
        """
        rows = await self._s.scalars(
            select(User)
            .where(or_(and_(User.role == Role.ADMIN, User.active.is_(True)), User.id == user_id))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return list(rows)

    async def add_if_new(self, user: User) -> bool:
        """Adres kayıtlıysa False döner; ihlal yalnız bu adımı geri alır."""
        try:
            async with self._s.begin_nested():
                self._s.add(user)
        except IntegrityError:
            return False
        return True


class SessionRepository(Repository[Session]):
    model = Session

    async def get_valid(self, hashed: str, now: datetime) -> Session | None:
        return await self.first(Session.token_hash == hashed, Session.expires_at > now)

    async def delete_token(self, hashed: str) -> None:
        await self._s.execute(delete(Session).where(Session.token_hash == hashed))

    async def delete_for_user(self, user_id: str, keep: str | None = None) -> None:
        await self._s.execute(delete(Session).where(Session.user_id == user_id, Session.token_hash != (keep or "")))

    async def delete_expired(self, now: datetime) -> None:
        await self._s.execute(delete(Session).where(Session.expires_at <= now))
