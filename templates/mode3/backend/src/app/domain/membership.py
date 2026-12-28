from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.domain.tenant import Tenant
from app.domain.user import User
from app.infra.database.base import Base, BoundRepository, PlatformRepository

INVITATION_VALID_FOR = timedelta(days=7)


class Role(StrEnum):
    SALES = "sales"
    MANAGER = "manager"
    ADMIN = "admin"


class MemberNotFound(AppError):
    code = "member_not_found"
    kind = "not_found"
    message = "Üye bulunamadı."


class LastAdmin(AppError):
    code = "last_admin"
    kind = "conflict"
    message = "Kurumun son yöneticisi kaldırılamaz."


class InvitationNotFound(AppError):
    code = "invitation_not_found"
    kind = "not_found"
    message = "Davet bulunamadı veya süresi dolmuş."


class Membership(Base):
    """Kullanıcının bir kurumdaki yeri. Rol kullanıcıda değil buradadır; kişi her kurumda ayrı rol taşır."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)

    __mapper_args__ = {"version_id_col": version}

    def change_role(self, role: Role, other_admins: int) -> None:
        if role != Role.ADMIN:
            self.ensure_admin_remains(other_admins)
        self.role = role

    def ensure_admin_remains(self, other_admins: int) -> None:
        if self.role == Role.ADMIN and other_admins == 0:
            raise LastAdmin()


class Invitation(Base):
    """Bir adresin kuruma daveti. Belirteç taşımaz: yalnız o adresle, yani adresi doğrulanmış hesapla kabul edilir."""

    __tablename__ = "invitations"
    __table_args__ = (UniqueConstraint("tenant_id", "email"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    email: Mapped[str] = mapped_column(String(254), index=True)
    role: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def is_valid(self, now: datetime) -> bool:
        return self.created_at > now - INVITATION_VALID_FOR


class MembershipRepository(PlatformRepository[Membership]):
    model = Membership

    async def find(self, user_id: str, tenant_id: str) -> Membership | None:
        return await self._first(Membership.user_id == user_id, Membership.tenant_id == tenant_id)

    async def list_for_user(self, user_id: str) -> list[tuple[Membership, Tenant]]:
        rows = await self._s.execute(
            select(Membership, Tenant)
            .join(Tenant, Tenant.id == Membership.tenant_id)
            .where(Membership.user_id == user_id)
            .order_by(Tenant.name, Tenant.id)
        )
        return [(membership, tenant) for membership, tenant in rows]

    async def add_if_new(self, membership: Membership) -> bool:
        try:
            async with self._s.begin_nested():
                self._s.add(membership)
        except IntegrityError:
            return False
        return True


class MemberRepository(BoundRepository[Membership]):
    """UnitOfWork'ün kurumundaki üyeler."""

    model = Membership

    async def get(self, member_id: str) -> Membership | None:
        return await self._first(Membership.id == member_id)

    async def find_user(self, user_id: str) -> Membership | None:
        return await self._first(Membership.user_id == user_id)

    async def is_member(self, email: str) -> bool:
        return await self._first(Membership.user_id.in_(select(User.id).where(User.email == email))) is not None

    async def count_other_admins(self, member_id: str) -> int:
        """Çağıran önce uow.tenant.lock() alır; yoksa iki istek aynı sayıyı okur."""
        return await self._count(Membership.role == Role.ADMIN, Membership.id != member_id)

    async def list_page(self, limit: int, offset: int) -> list[tuple[Membership, User]]:
        rows = await self._s.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(*self._always())
            .order_by(User.email)
            .limit(limit)
            .offset(offset)
        )
        return [(membership, user) for membership, user in rows]

    async def get_with_user(self, member_id: str) -> tuple[Membership, User] | None:
        query = select(Membership, User).join(User, User.id == Membership.user_id)
        row = (await self._s.execute(query.where(*self._always(), Membership.id == member_id))).first()
        return (row[0], row[1]) if row else None

    async def count(self) -> int:
        return await self._count()


class InvitationRepository(PlatformRepository[Invitation]):
    model = Invitation

    async def list_for_email(self, email: str, now: datetime) -> list[tuple[Invitation, Tenant]]:
        rows = await self._s.execute(
            select(Invitation, Tenant)
            .join(Tenant, Tenant.id == Invitation.tenant_id)
            .where(Invitation.email == email, Invitation.created_at > now - INVITATION_VALID_FOR)
            .order_by(Tenant.name, Tenant.id)
        )
        return [(invitation, tenant) for invitation, tenant in rows]

    async def get_for_email(self, invitation_id: str, email: str, *, for_update: bool = False) -> Invitation | None:
        return await self._first(Invitation.id == invitation_id, Invitation.email == email, for_update=for_update)

    async def delete_expired(self, now: datetime) -> None:
        await self._s.execute(delete(Invitation).where(Invitation.created_at <= now - INVITATION_VALID_FOR))


class TenantInvitationRepository(BoundRepository[Invitation]):
    """UnitOfWork'ün kurumunun davetleri."""

    model = Invitation

    async def get(self, invitation_id: str) -> Invitation | None:
        return await self._first(Invitation.id == invitation_id)

    async def list_all(self) -> list[Invitation]:
        return await self._list(order_by=(Invitation.email,))

    async def delete_for_email(self, email: str) -> None:
        await self._s.execute(delete(Invitation).where(*self._always(), Invitation.email == email))

    async def add_if_new(self, invitation: Invitation, now: datetime) -> bool:
        """Adresin bekleyen daveti varsa False döner; süresi dolmuşsa yenisi yerine geçer."""
        await self._s.execute(
            delete(Invitation).where(
                *self._always(), Invitation.email == invitation.email,
                Invitation.created_at <= now - INVITATION_VALID_FOR,
            )
        )
        try:
            async with self._s.begin_nested():
                self.add(invitation)
        except IntegrityError:
            return False
        return True
