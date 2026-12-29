from pydantic import Field

from app.core.schema import Email, InModel, NewPassword, OutModel, PageIn, VersionIn
from app.domain.user import Role


class CreateUserIn(InModel):
    email: Email
    name: str = Field(min_length=1, max_length=120)
    role: Role
    password: NewPassword


class SetRoleIn(VersionIn):
    role: Role


class ResetPasswordIn(VersionIn):
    password: NewPassword


class RecoverPasswordIn(InModel):
    """Komut satırı içindir; oradaki kişi kaydın kimliğini ve sürümünü bilmez."""

    email: Email
    password: NewPassword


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
