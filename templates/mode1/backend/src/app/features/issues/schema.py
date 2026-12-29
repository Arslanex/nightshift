from datetime import datetime

from pydantic import Field

from app.core.schema import InModel, OutModel


class CreateDraftIn(InModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=50_000)


class IssueOut(OutModel):
    id: str
    title: str
    body: str
    status: str
    published_at: datetime | None


class IssueListOut(OutModel):
    items: list[IssueOut]
