import re

from pydantic import Field, field_validator

from app.core.schema import InModel, OutModel


class CreateTenantIn(InModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def _no_link(cls, name: str) -> str:
        """Ad, davet e-postasıyla yabancılara gider; içinde bağlantı taşıyamaz."""
        if re.search(r"://|www\.|\.\w{2,}/|[\x00-\x1f]", name, re.I):
            raise ValueError("Kurum adında bağlantı olamaz.")
        return name


class TenantOut(OutModel):
    id: str
    name: str
    status: str


class TenantListOut(OutModel):
    items: list[TenantOut]
    total: int
