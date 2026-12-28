import asyncio
from datetime import timedelta

import pytest

from app.core.clock import utcnow
from app.core.ids import new_id
from app.domain.job import Job
from app.workers import handlers, loop
from app.workers.handlers import Context


@pytest.fixture
def ctx(runtime):
    return Context(runtime.uow_factory, runtime.mailer, "https://site")


@pytest.fixture
def leave(runtime):
    """await leave() → sıraya bir iş bırakır."""

    async def add() -> None:
        uow = runtime.uow_factory()
        async with uow:
            uow.jobs.add(Job(id=new_id(), kind="deneme", payload={"id": "1"}, run_at=utcnow()))
            await uow.commit()

    return add


@pytest.fixture
def handler(monkeypatch):
    """İşin yapacağı şeyi test belirler: handler(async def f(payload, ctx))"""
    return lambda f: monkeypatch.setitem(handlers.HANDLERS, "deneme", f)


async def test_is_bir_kez_calisir_ve_biter(ctx, leave, handler, db):
    seen = []

    async def work(payload, _):
        seen.append(payload)

    handler(work)
    await leave()
    assert await loop.run_one(ctx) is True
    assert await loop.run_one(ctx) is False
    assert seen == [{"id": "1"}]
    assert await db("SELECT status, attempts, locked_until FROM jobs") == [("done", 1, None)]


async def test_hatali_is_ileri_alinir_ve_hata_metni_yazilmaz(ctx, leave, handler, db):
    async def work(*_):
        raise ValueError("ada@example.com reddedildi")

    handler(work)
    await leave()
    await loop.run_one(ctx)
    assert await loop.run_one(ctx) is False  # hemen değil, süre geçince
    assert await db("SELECT status, attempts, error, run_at > now() FROM jobs") == [("pending", 1, "ValueError", True)]
    for _ in range(4):
        await db("UPDATE jobs SET run_at = now() - interval '1 second'")
        await loop.run_one(ctx)
    assert await db("SELECT status, attempts FROM jobs") == [("failed", 5)]


async def test_iki_worker_ayni_isi_almaz(ctx, leave, handler):
    seen = []

    async def work(*_):
        seen.append(1)
        await asyncio.sleep(0.05)

    handler(work)
    for _ in range(4):
        await leave()
    for _ in range(4):
        await asyncio.gather(*(loop.run_one(ctx) for _ in range(4)))
    assert len(seen) == 4


async def test_olen_workerin_isi_sure_dolunca_yeniden_alinir_gec_kalan_sonucu_ezmez(ctx, leave, handler, db):
    started, finish = asyncio.Event(), asyncio.Event()

    async def slow(*_):
        started.set()
        await finish.wait()
        raise ValueError

    async def quick(*_):
        pass

    handler(slow)
    await leave()
    first = asyncio.create_task(loop.run_one(ctx))
    await started.wait()
    assert await loop.run_one(ctx) is False  # süre dolmadan kimse almaz
    await db("UPDATE jobs SET locked_until = now() - interval '1 second'")
    handler(quick)
    assert await loop.run_one(ctx) is True
    finish.set()
    await first
    assert await db("SELECT status, attempts, error FROM jobs") == [("done", 2, None)]


async def test_takilan_is_kesilir(ctx, leave, handler, db, monkeypatch):
    async def stuck(*_):
        await asyncio.sleep(1)

    monkeypatch.setattr(loop, "_TIMEOUT", 0.01)
    handler(stuck)
    await leave()
    await loop.run_one(ctx)
    assert await db("SELECT status, error FROM jobs") == [("pending", "TimeoutError")]


async def test_dongu_hatada_olmez_durdurulunca_biter(ctx, leave, handler, monkeypatch):
    stop, calls = asyncio.Event(), []

    async def work(*_):
        stop.set()

    async def schedule(*_):
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError

    handler(work)
    monkeypatch.setattr(loop, "run_schedule", schedule)
    await leave()
    await asyncio.wait_for(loop.run(ctx, 0.01, stop), 5)
    assert len(calls) == 2


async def test_zamanlanmis_temizlik_yalniz_suresi_dolani_siler(ctx, sign_in, client, db):
    sales = await sign_in("sales")
    await client.post("/auth/login", json={"email": "x@example.com", "password": "yanlis"})
    await client.post("/auth/forgot-password", json={"email": "x@example.com"})
    next_run = {}
    await loop.run_schedule(ctx, next_run)
    counts = "SELECT (SELECT count(*) FROM sessions), (SELECT count(*) FROM login_attempts), " \
             "(SELECT count(*) FROM password_resets)"
    assert await db(counts) == [(1, 1, 1)] and (await sales.get("/contacts")).status_code == 200
    await db("UPDATE sessions SET expires_at = now() - interval '1 second'")
    await db("UPDATE login_attempts SET started_at = now() - interval '1 day'")
    await db("UPDATE password_resets SET requested_at = now() - interval '1 day'")
    await loop.run_schedule(ctx, next_run)
    assert await db(counts) == [(1, 1, 1)]  # aralık dolmadı
    next_run.clear()
    await loop.run_schedule(ctx, next_run)
    assert await db(counts) == [(0, 0, 0)]


async def test_hata_veren_veya_takilan_zamanlanmis_is_otekileri_durdurmaz(ctx, monkeypatch):
    seen = []

    async def broken(_):
        raise ConnectionError

    async def stuck(_):
        await asyncio.sleep(1)
        seen.append("takılan")

    async def fine(_):
        seen.append("sağlam")

    monkeypatch.setattr(loop, "_TIMEOUT", 0.01)
    monkeypatch.setattr(loop, "SCHEDULE", [(timedelta(hours=1), task) for task in (broken, stuck, fine)])
    await loop.run_schedule(ctx, {})
    assert seen == ["sağlam"]
