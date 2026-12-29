"""Kayıtların ve depoların ortak tabanı. domain/, infra'dan yalnız bu dosyayı import eder."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Bütün kayıtların tabanı."""


class Repository[M: Base]:
    """Bütün depoların tabanı. Her tabloda aynı olan iş burada bir kez yazılır.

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
