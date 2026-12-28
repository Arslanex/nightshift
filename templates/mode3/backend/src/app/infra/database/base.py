"""Kayıtların ve depoların ortak tabanı. domain/, infra'dan yalnız bu dosyayı import eder."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, ForeignKey, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Bütün kayıtların tabanı."""


class TenantMixin:
    """Kuruma ait kayıt. Tablosu satır düzeyi güvenlik (RLS) taşır; migration'da `protect_tenant_table` çağrılır."""

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))


class Repository[M: Base]:
    """Kurum tablolarının deposu. Kurum süzgeci yazılmaz; onu veritabanı uygular.

    Alt sınıf yalnız `model` verir ve kendi tablosuna özel sorguları ekler.
    Tek tablonun ihtiyacı buraya eklenmez. Kayıt değişikliği için metot yoktur:
    oturumdan gelen kaydın alanı değişince commit onu kendisi yazar.
    """

    model: type[M]

    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, key: Any, *, for_update: bool = False) -> M | None:
        """`for_update`: okunan satır commit'e kadar kilitlenir; aynı kaydın durumunu iki istek birden değiştiremez."""
        return await self._s.get(self.model, key, with_for_update=True if for_update else None)

    def add(self, record: M) -> M:
        self._s.add(record)
        return record

    async def delete(self, record: M) -> None:
        await self._s.delete(record)

    async def first(self, *where: ColumnElement[bool]) -> M | None:
        return await self._s.scalar(select(self.model).where(*where).limit(1))

    async def list(
        self,
        *where: ColumnElement[bool],
        order_by: Sequence[Any] = (),
        limit: int | None = None,
        offset: int = 0,
    ) -> list[M]:
        rows = await self._s.scalars(
            select(self.model).where(*where).order_by(*order_by).limit(limit).offset(offset)
        )
        return list(rows)

    async def count(self, *where: ColumnElement[bool]) -> int:
        return await self._s.scalar(select(func.count()).select_from(self.model).where(*where)) or 0

    async def exists(self, *where: ColumnElement[bool]) -> bool:
        return await self.first(*where) is not None


class PlatformRepository[M: Base]:
    """Kurum bilinmeden okunan tabloların deposu. Bu tablolarda RLS yoktur.

    Koşulsuz okuma dışarıya açık değildir: alt sınıfın her metodu anahtarını kendisi ister.
    """

    model: type[M]

    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    def add(self, record: M) -> M:
        self._s.add(record)
        return record

    async def delete(self, record: M) -> None:
        await self._s.delete(record)

    async def _first(self, *where: ColumnElement[bool], for_update: bool = False) -> M | None:
        query = select(self.model).where(*self._always(), *where).limit(1)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        return await self._s.scalar(query)

    async def _list(self, *where: ColumnElement[bool], order_by: Sequence[Any] = ()) -> list[M]:
        return list(await self._s.scalars(select(self.model).where(*self._always(), *where).order_by(*order_by)))

    async def _count(self, *where: ColumnElement[bool]) -> int:
        return await self._s.scalar(select(func.count()).select_from(self.model).where(*self._always(), *where)) or 0

    def _always(self) -> list[ColumnElement[bool]]:
        return []


class BoundRepository[M: Base](PlatformRepository[M]):
    """Platform tablosunun tek kuruma bağlı hali. Kurumu UnitOfWork verir; her sorgu onunla süzülür, her kayıt onu alır."""

    def __init__(self, session: AsyncSession, tenant_id: str) -> None:
        super().__init__(session)
        self._tenant_id = tenant_id

    def add(self, record: M) -> M:
        record.tenant_id = self._tenant_id
        return super().add(record)

    def _always(self) -> list[ColumnElement[bool]]:
        return [self.model.tenant_id == self._tenant_id]
