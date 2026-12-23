from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.domain.issue import Delivery, DeliveryStatus, Issue, IssueStatus
from app.domain.subscriber import Subscriber, SubscriberStatus


class Base(DeclarativeBase):
    pass


class IssueRow(Base):
    __tablename__ = "issues"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @classmethod
    def from_domain(cls, issue: Issue) -> "IssueRow":
        return cls(
            id=issue.id,
            title=issue.title,
            body=issue.body,
            status=issue.status.value,
            published_at=issue.published_at,
        )

    def to_domain(self) -> Issue:
        return Issue(
            id=self.id,
            title=self.title,
            body=self.body,
            status=IssueStatus(self.status),
            published_at=self.published_at,
        )


class SubscriberRow(Base):
    __tablename__ = "subscribers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    status: Mapped[str] = mapped_column(String(16))
    unsubscribe_token: Mapped[str] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    @classmethod
    def from_domain(cls, subscriber: Subscriber) -> "SubscriberRow":
        return cls(
            id=subscriber.id,
            email=subscriber.email,
            status=subscriber.status.value,
            unsubscribe_token=subscriber.unsubscribe_token,
            created_at=subscriber.created_at,
        )

    def to_domain(self) -> Subscriber:
        return Subscriber(
            id=self.id,
            email=self.email,
            status=SubscriberStatus(self.status),
            unsubscribe_token=self.unsubscribe_token,
            created_at=self.created_at,
        )


class DeliveryRow(Base):
    __tablename__ = "deliveries"

    issue_id: Mapped[str] = mapped_column(ForeignKey("issues.id"), primary_key=True)
    subscriber_id: Mapped[str] = mapped_column(ForeignKey("subscribers.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @classmethod
    def from_domain(cls, delivery: Delivery) -> "DeliveryRow":
        return cls(
            issue_id=delivery.issue_id,
            subscriber_id=delivery.subscriber_id,
            status=delivery.status.value,
            sent_at=delivery.sent_at,
        )

    def to_domain(self) -> Delivery:
        return Delivery(
            issue_id=self.issue_id,
            subscriber_id=self.subscriber_id,
            status=DeliveryStatus(self.status),
            sent_at=self.sent_at,
        )
