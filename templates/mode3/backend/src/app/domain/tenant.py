from datetime import datetime

from sqlalchemy import DateTime, String, select
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.infra.database.base import Base, PlatformRepository


class TenantNotFound(AppError):
    code = "tenant_not_found"
    kind = "not_found"
    message = "Kurum bulunamadı."


class TenantNotSelected(AppError):
    code = "tenant_not_selected"
    kind = "forbidden"
    message = "Önce çalışacağınız kurumu seçin."


class TenantSuspended(AppError):
    code = "tenant_suspended"
    kind = "forbidden"
    message = "Bu kurumun kullanımı durdurulmuş."


class Tenant(Base):
    """Müşteri kurum."""

    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16), default="active")  # active, suspended
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    def ensure_active(self) -> None:
        if self.status != "active":
            raise TenantSuspended()


class TenantRepository(PlatformRepository[Tenant]):
    model = Tenant

    async def get(self, tenant_id: str) -> Tenant | None:
        return await self._first(Tenant.id == tenant_id)

    async def lock(self, tenant_id: str) -> None:
        """`CurrentTenantRepository.lock` ile aynı kilit: davet kabulü, üyeyi çıkarma ve davetle sırayla yürür."""
        await self._s.execute(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update(key_share=True))

    async def list_all(self) -> list[Tenant]:
        """Yalnız komut satırı içindir."""
        return await self._list(order_by=(Tenant.name, Tenant.id))

    async def list_active_ids(self) -> list[str]:
        """Yalnız worker içindir: kurum başına iş bırakır."""
        return list(await self._s.scalars(select(Tenant.id).where(Tenant.status == "active").order_by(Tenant.id)))


class CurrentTenantRepository(PlatformRepository[Tenant]):
    """UnitOfWork'ün kendi kurumu."""

    model = Tenant

    def __init__(self, session, tenant_id: str) -> None:
        super().__init__(session)
        self._tenant_id = tenant_id

    async def get(self) -> Tenant:
        return await self._s.scalar(select(Tenant).where(Tenant.id == self._tenant_id))

    async def lock(self) -> None:
        """Sayıma dayalı kurallar (son yönetici, üye sınırı) sırayla yürür. Kayıt eklemeyi bekletmez."""
        await self._s.execute(select(Tenant.id).where(Tenant.id == self._tenant_id).with_for_update(key_share=True))
