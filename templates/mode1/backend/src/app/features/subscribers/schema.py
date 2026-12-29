from pydantic import EmailStr, Field, field_validator

from app.core.schema import InModel


class SubscribeIn(InModel):
    email: EmailStr = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


class UnsubscribeIn(InModel):
    token: str = Field(min_length=16, max_length=128)
