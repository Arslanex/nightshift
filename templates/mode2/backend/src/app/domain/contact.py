from datetime import datetime

from sqlalchemy import ColumnElement, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.infra.database.base import Base, Repository


class ContactNotFound(AppError):
    code = "contact_not_found"
    kind = "not_found"
    message = "Kişi bulunamadı."


class ContactArchived(AppError):
    code = "contact_archived"
    kind = "conflict"
    message = "Arşivlenmiş kişi değiştirilemez."


class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(254))
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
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

    def _scope(self, owner_id: str | None) -> list[ColumnElement[bool]]:
        """Arşivlenmemiş kayıtlar. `owner_id` None: herkesinki. Kimin neyi göreceğine burada karar verilmez."""
        where = [Contact.archived_at.is_(None)]
        if owner_id is not None:
            where.append(Contact.owner_id == owner_id)
        return where
