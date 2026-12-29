"""İşi sahiplenir, çalıştırır, sonucunu yazar."""

import asyncio
import logging
from datetime import datetime

from app.core.clock import utcnow
from app.domain.job import LEASE
from app.workers.handlers import HANDLERS, SCHEDULE, Context

log = logging.getLogger("worker")
_TIMEOUT = LEASE.total_seconds() / 2  # süre dolmadan kesilir; aynı iş iki worker'da birden yürümez


async def run(ctx: Context, poll_seconds: float, stop: asyncio.Event) -> None:
    """`stop` gelince elindeki işi bitirip durur."""
    next_run: dict[int, datetime] = {}
    while not stop.is_set():
        worked = False
        try:
            await run_schedule(ctx, next_run)
            worked = await run_one(ctx)
        except Exception as exc:  # veritabanı yoksa worker ölmez, bekler
            log.error("worker bekliyor: %s", type(exc).__name__)
        if not worked:
            try:
                await asyncio.wait_for(stop.wait(), poll_seconds)
            except TimeoutError:
                pass


async def run_schedule(ctx: Context, next_run: dict[int, datetime]) -> None:
    for i, (every, task) in enumerate(SCHEDULE):
        if (now := utcnow()) >= next_run.get(i, now):
            next_run[i] = now + every
            try:  # biri hata verir veya takılırsa ötekiler ve sıradaki işler beklemez
                async with asyncio.timeout(_TIMEOUT):
                    await task(ctx)
            except Exception as exc:
                log.error("zamanlanmış iş hatası: %s: %s", task.__name__, type(exc).__name__)


async def run_one(ctx: Context) -> bool:
    """Bir iş alıp çalıştırır. Sırada iş yoksa False döner."""
    uow = ctx.uow_factory()
    async with uow:
        job = await uow.jobs.next_due(utcnow())
        if job is None:
            return False
        taken = job.take(utcnow())
        await uow.commit()  # satır kilidi iş süresince tutulmaz
    if not taken:
        log.error("iş bırakıldı: %s %s", job.kind, job.id)
        return True

    error = None
    try:
        async with asyncio.timeout(_TIMEOUT):
            await HANDLERS[job.kind](job.payload, ctx)
    except Exception as exc:
        error = type(exc).__name__  # hatanın metni yazılmaz; içinde adres olabilir

    async with uow:
        current = await uow.jobs.get(job.id, for_update=True)
        if current is None or current.attempts != job.attempts or current.status != "pending":
            return True  # süre dolmuş, işi başka worker almış; sonucu o yazar
        if error is None:
            current.succeed()
        else:
            current.fail(error, utcnow())
            log.log(
                logging.ERROR if current.status == "failed" else logging.WARNING,
                "iş hatası: %s %s deneme %s: %s", job.kind, job.id, job.attempts, error,
            )
        await uow.commit()
    return True
