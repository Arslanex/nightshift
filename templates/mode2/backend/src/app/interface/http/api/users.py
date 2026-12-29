from typing import Annotated

from fastapi import APIRouter, Query

from app.core.schema import VersionIn
from app.features.users import service
from app.features.users.schema import CreateUserIn, ListUsersIn, ResetPasswordIn, SetRoleIn, UserListOut, UserOut
from app.interface.http.deps import CurrentActor, Hasher, Uow

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=UserListOut)
async def list_users(data: Annotated[ListUsersIn, Query()], actor: CurrentActor, uow: Uow) -> UserListOut:
    return await service.list_users(data, actor, uow)


@router.post("", response_model=UserOut, status_code=201)
async def create(data: CreateUserIn, actor: CurrentActor, uow: Uow, hasher: Hasher) -> UserOut:
    return await service.create(data, actor, uow, hasher)


@router.post("/{user_id}/role", response_model=UserOut)
async def set_role(user_id: str, data: SetRoleIn, actor: CurrentActor, uow: Uow) -> UserOut:
    return await service.set_role(user_id, data, actor, uow)


@router.post("/{user_id}/password", response_model=UserOut)
async def reset_password(
    user_id: str, data: ResetPasswordIn, actor: CurrentActor, uow: Uow, hasher: Hasher
) -> UserOut:
    return await service.reset_password(user_id, data, actor, uow, hasher)


@router.post("/{user_id}/deactivate", response_model=UserOut)
async def deactivate(user_id: str, data: VersionIn, actor: CurrentActor, uow: Uow) -> UserOut:
    return await service.deactivate(user_id, data, actor, uow)


@router.post("/{user_id}/activate", response_model=UserOut)
async def activate(user_id: str, data: VersionIn, actor: CurrentActor, uow: Uow) -> UserOut:
    return await service.activate(user_id, data, actor, uow)
