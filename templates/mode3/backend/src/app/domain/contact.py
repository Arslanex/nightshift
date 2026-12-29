from datetime import datetime

from sqlalchemy import ColumnElement, DateTime, ForeignKeyConstraint, Index, Integer, String, UniqueConstraint, update
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.infra.database.base import Base, Repository, TenantMixin


class ContactNotFound(AppError):
    code = "contact_not_found"
    kind = "not_found"
    message = "Kişi bulunamadı."


class ContactArchived(AppError):
    code = "contact_archived"
    kind = "conflict"
    message = "Arşivlenmiş kişi değiştirilemez."


class Contact(TenantMixin, Base):
    __tablename__ = "contacts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),  # buna bağlanan kayıt (tenant_id, contact_id) ile bağlanır
        # Sahip o kurumun üyesidir; başka kurumun kullanıcısına kişi atanamaz.
        ForeignKeyConstraint(["tenant_id", "owner_id"], ["memberships.tenant_id", "memberships.user_id"]),
        Index("ix_contacts_tenant_id_owner_id", "tenant_id", "owner_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(254))
    owner_id: Mapped[str] = mapped_column(String(32))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer)

    __mapper_args__ = {"version_id_col": version}

    def ensure_open(self) -> None:
        if self.archived_at is not None:
            raise ContactArchived()

    def archive(self, now: datetime) -> None:
        self.ensure_open()
        self.archived_at = now


class ContactRepository(Repository[Contact]):
    model = Contact

    async def list_scoped(self, owner_id: str | None, limit: int, offset: int) -> list[Contact]:
        return await self.list(
            *self._scope(owner_id), order_by=(Contact.name, Contact.id), limit=limit, offset=offset
        )

    async def count_scoped(self, owner_id: str | None) -> int:
        return await self.count(*self._scope(owner_id))

    async def count_owned(self, user_id: str) -> int:
        """Arşivlenmişler dahil."""
        return await self.count(Contact.owner_id == user_id)

    async def transfer(self, from_user_id: str, to_user_id: str) -> None:
        await self._s.execute(
            update(Contact)
            .where(Contact.owner_id == from_user_id)
            .values(owner_id=to_user_id, version=Contact.version + 1)
        )

    def _scope(self, owner_id: str | None) -> list[ColumnElement[bool]]:
        """Arşivlenmemiş kayıtlar. `owner_id` None: herkesinki. Kimin neyi göreceğine burada karar verilmez."""
        where = [Contact.archived_at.is_(None)]
        if owner_id is not None:
            where.append(Contact.owner_id == owner_id)
        return where
