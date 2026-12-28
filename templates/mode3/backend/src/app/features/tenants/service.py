"""Kurumun kendisi. Kurum bilinmeden çalışır; bu yüzden PlatformUnitOfWork alır."""

from app.core.clock import utcnow
from app.core.ids import new_id
from app.domain.attempt import TENANT, TooManyAttempts
from app.domain.membership import Membership, Role
from app.domain.tenant import Tenant, TenantNotFound
from app.features.tenants.schema import CreateTenantIn, TenantListOut, TenantOut
from app.infra.database.uow import PlatformUnitOfWork


async def create(data: CreateTenantIn, user_id: str, uow: PlatformUnitOfWork) -> TenantOut:
    """Kurumu açan kişi ilk yöneticisi olur."""
    tenant = Tenant(id=new_id(), name=data.name, status="active", created_at=utcnow())
    async with uow:
        if not await uow.attempts.register(TENANT, user_id, tenant.created_at):
            raise TooManyAttempts()
        uow.tenants.add(tenant)
        await uow.flush()  # üyelik, kurumun satırını gösterir
        uow.memberships.add(Membership(id=new_id(), tenant_id=tenant.id, user_id=user_id, role=Role.ADMIN))
        await uow.commit()
    return TenantOut.model_validate(tenant)


async def list_mine(user_id: str, uow: PlatformUnitOfWork) -> TenantListOut:
    async with uow:
        rows = await uow.memberships.list_for_user(user_id)
    items = [TenantOut.model_validate(tenant) for _, tenant in rows]
    return TenantListOut(items=items, total=len(items))


async def list_all(uow: PlatformUnitOfWork) -> TenantListOut:
    """Yalnız komut satırından: platformu işleten kişi bütün kurumları görür."""
    async with uow:
        tenants = await uow.tenants.list_all()
    return TenantListOut(items=[TenantOut.model_validate(t) for t in tenants], total=len(tenants))


async def set_status(tenant_id: str, status: str, uow: PlatformUnitOfWork) -> TenantOut:
    """Yalnız komut satırından. Durdurulan kurumun üyeleri giremez, işleri bekler; verisi durur."""
    async with uow:
        tenant = await uow.tenants.get(tenant_id)
        if tenant is None:
            raise TenantNotFound()
        tenant.status = status
        await uow.commit()
    return TenantOut.model_validate(tenant)
