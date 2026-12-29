from typing import Annotated

from fastapi import APIRouter, Query

from app.features.members import service
from app.features.members.schema import (
    InvitationListOut,
    InvitationOut,
    InviteMemberIn,
    ListMembersIn,
    MemberListOut,
    MemberOut,
    MyInvitationListOut,
    RemoveMemberIn,
    SetRoleIn,
)
from app.interface.http.deps import CurrentActor, CurrentUser, PlatformUow, Uow

router = APIRouter(tags=["members"])


@router.get("/members", response_model=MemberListOut)
async def list_members(data: Annotated[ListMembersIn, Query()], actor: CurrentActor, uow: Uow) -> MemberListOut:
    return await service.list_members(data, actor, uow)


@router.post("/members/{member_id}/role", response_model=MemberOut)
async def set_role(member_id: str, data: SetRoleIn, actor: CurrentActor, uow: Uow) -> MemberOut:
    return await service.set_role(member_id, data, actor, uow)


@router.post("/members/{member_id}/remove", status_code=204)
async def remove(member_id: str, data: RemoveMemberIn, actor: CurrentActor, uow: Uow) -> None:
    await service.remove(member_id, data, actor, uow)


@router.get("/invitations", response_model=InvitationListOut)
async def list_invitations(actor: CurrentActor, uow: Uow) -> InvitationListOut:
    return await service.list_invitations(actor, uow)


@router.post("/invitations", response_model=InvitationOut, status_code=201)
async def invite(data: InviteMemberIn, actor: CurrentActor, uow: Uow) -> InvitationOut:
    return await service.invite(data, actor, uow)


@router.delete("/invitations/{invitation_id}", status_code=204)
async def cancel_invitation(invitation_id: str, actor: CurrentActor, uow: Uow) -> None:
    await service.cancel_invitation(invitation_id, actor, uow)


@router.get("/my-invitations", response_model=MyInvitationListOut)
async def list_my_invitations(user_id: CurrentUser, uow: PlatformUow) -> MyInvitationListOut:
    return await service.list_my_invitations(user_id, uow)


@router.post("/my-invitations/{invitation_id}/accept", status_code=204)
async def accept_invitation(invitation_id: str, user_id: CurrentUser, uow: PlatformUow) -> None:
    await service.accept_invitation(invitation_id, user_id, uow)
