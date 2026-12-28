from pydantic import Field

from app.core.schema import Email, InModel, OutModel, PageIn, VersionIn
from app.domain.membership import Role


class ListMembersIn(PageIn):
    pass


class SetRoleIn(VersionIn):
    role: Role


class RemoveMemberIn(VersionIn):
    successor_id: str | None = Field(None, min_length=1, max_length=32)  # kayıtlarını devralacak üye


class InviteMemberIn(InModel):
    email: Email
    role: Role


class MemberOut(OutModel):
    id: str
    user_id: str
    name: str
    email: str
    role: Role
    version: int


class MemberListOut(OutModel):
    items: list[MemberOut]
    total: int


class InvitationOut(OutModel):
    id: str
    email: str
    role: Role


class InvitationListOut(OutModel):
    items: list[InvitationOut]
    total: int


class MyInvitationOut(OutModel):
    id: str
    tenant_name: str
    role: Role


class MyInvitationListOut(OutModel):
    items: list[MyInvitationOut]
    total: int
