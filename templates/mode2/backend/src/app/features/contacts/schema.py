from datetime import datetime

from pydantic import EmailStr, Field

from app.core.schema import InModel, OutModel, PageIn, VersionIn


class CreateContactIn(InModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = Field(None, max_length=254)


class UpdateContactIn(VersionIn):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = Field(max_length=254)


class ListContactsIn(PageIn):
    pass


class ContactOut(OutModel):
    id: str
    name: str
    email: str | None
    owner_id: str
    archived_at: datetime | None
    version: int


class ContactListOut(OutModel):
    items: list[ContactOut]
    total: int
