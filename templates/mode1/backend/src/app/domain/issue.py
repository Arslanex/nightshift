from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.infra.database.base import Base, Repository


class IssueStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


class IssueAlreadyPublished(AppError):
    code = "issue_already_published"
    kind = "conflict"
    message = "Bülten zaten yayınlanmış."


class Issue(Base):
    __tablename__ = "issues"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def is_public(self) -> bool:
        return self.status == IssueStatus.PUBLISHED

    def publish(self, now: datetime) -> None:
        if self.status != IssueStatus.DRAFT:
            raise IssueAlreadyPublished()
        self.status = IssueStatus.PUBLISHED
        self.published_at = now


class IssueRepository(Repository[Issue]):
    model = Issue

    async def list_published(self, limit: int, offset: int) -> list[Issue]:
        return await self.list(
            Issue.status == IssueStatus.PUBLISHED,
            order_by=(Issue.published_at.desc(), Issue.id),
            limit=limit,
            offset=offset,
        )
