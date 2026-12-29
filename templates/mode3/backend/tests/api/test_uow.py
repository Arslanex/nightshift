import asyncio

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infra.database.uow import PlatformUnitOfWork


async def test_ic_ice_acilamaz_art_arda_acilir() -> None:
    uow = PlatformUnitOfWork(async_sessionmaker())
    async with uow:
        with pytest.raises(RuntimeError):
            async with uow:
                pass
    async with uow:
        pass


async def test_iptal_edilen_iste_oturum_yine_kapanir(monkeypatch) -> None:
    closing, closed = asyncio.Event(), asyncio.Event()

    async def slow_close(_) -> None:
        closing.set()
        await asyncio.sleep(0.05)
        closed.set()

    monkeypatch.setattr(AsyncSession, "close", slow_close)

    async def request() -> None:
        async with PlatformUnitOfWork(async_sessionmaker()):
            pass

    task = asyncio.create_task(request())
    await closing.wait()
    task.cancel()
    await asyncio.wait([task])
    await asyncio.wait_for(closed.wait(), 1)
