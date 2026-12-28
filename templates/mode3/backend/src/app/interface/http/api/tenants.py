from fastapi import APIRouter

from app.features.tenants import service
from app.features.tenants.schema import CreateTenantIn, TenantListOut, TenantOut
from app.interface.http.deps import CurrentUser, PlatformUow

router = APIRouter(prefix="/tenants", tags=["tenants"])


@router.get("", response_model=TenantListOut)
async def list_mine(user_id: CurrentUser, uow: PlatformUow) -> TenantListOut:
    return await service.list_mine(user_id, uow)


@router.post("", response_model=TenantOut, status_code=201)
async def create(data: CreateTenantIn, user_id: CurrentUser, uow: PlatformUow) -> TenantOut:
    return await service.create(data, user_id, uow)
