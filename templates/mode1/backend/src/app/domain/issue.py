from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from app.core.errors import AppError


class IssueStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"


class IssueAlreadyPublished(AppError):
    code = "issue_already_published"
    kind = "conflict"
    message = "Bülten zaten yayınlanmış."


@dataclass(frozen=True)
class Issue:
    id: str
    title: str
    body: str
    status: IssueStatus
    published_at: datetime | None = None

    @property
    def is_public(self) -> bool:
        return self.status is IssueStatus.PUBLISHED

    def publish(self, now: datetime) -> "Issue":
        if self.status is not IssueStatus.DRAFT:
            raise IssueAlreadyPublished()
        return replace(self, status=IssueStatus.PUBLISHED, published_at=now)


@dataclass(frozen=True)
class Delivery:
    issue_id: str
    subscriber_id: str
    status: DeliveryStatus
    sent_at: datetime | None = None

    def mark_sent(self, now: datetime) -> "Delivery":
        return replace(self, status=DeliveryStatus.SENT, sent_at=now)
