from pydantic import EmailStr, Field, field_validator

from app.core.schema import InModel, NewPassword, OutModel, PageIn, VersionIn
from app.domain.user import Role


class CreateUserIn(InModel):
    email: EmailStr = Field(max_length=254)
    name: str = Field(min_length=1, max_length=120)
    role: Role
    password: NewPassword

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


class SetRoleIn(VersionIn):
    role: Role


class ListUsersIn(PageIn):
    pass


class UserOut(OutModel):
    id: str
    email: str
    name: str
    role: Role
    active: bool
    version: int


class UserListOut(OutModel):
    items: list[UserOut]
    total: int
