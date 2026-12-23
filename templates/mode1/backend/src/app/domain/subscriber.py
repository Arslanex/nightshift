from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from app.core.errors import AppError


class SubscriberStatus(StrEnum):
    ACTIVE = "active"
    UNSUBSCRIBED = "unsubscribed"


class SubscriberEmailTaken(AppError):
    code = "subscriber_email_taken"
    kind = "conflict"
    message = "Bu adres zaten kayıtlı."


@dataclass(frozen=True)
class Subscriber:
    id: str
    email: str
    status: SubscriberStatus
    unsubscribe_token: str
    created_at: datetime

    @property
    def is_active(self) -> bool:
        return self.status is SubscriberStatus.ACTIVE

    def unsubscribe(self) -> "Subscriber":
        return replace(self, status=SubscriberStatus.UNSUBSCRIBED)

    def reactivate(self) -> "Subscriber":
        return replace(self, status=SubscriberStatus.ACTIVE)
