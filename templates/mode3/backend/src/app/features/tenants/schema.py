from pydantic import Field

from app.core.schema import InModel, OutModel


class CreateTenantIn(InModel):
    name: str = Field(min_length=1, max_length=120)


class TenantOut(OutModel):
    id: str
    name: str
    status: str


class TenantListOut(OutModel):
    items: list[TenantOut]
    total: int
