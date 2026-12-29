"""İşi sahiplenir, kurumunun kapsamını kurar, çalıştırır, sonucunu yazar."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.core import log as log_context
from app.core.actor import Actor
from app.core.clock import utcnow
from app.domain.job import LEASE, Job, JobKind
from app.infra.database.uow import PlatformUnitOfWork, UnitOfWork
from app.workers.handlers import PLATFORM_HANDLERS, PLATFORM_SCHEDULE, TENANT_HANDLERS, TENANT_SCHEDULE, Context

log = logging.getLogger("worker")
_TIMEOUT = LEASE.total_seconds() / 2  # süre dolmadan kesilir; aynı iş iki worker'da birden yürümez


@dataclass(frozen=True)
class Deps:
    """main.py kurar. Handler'a fabrika verilmez; kurulmuş UnitOfWork verilir."""

    platform_uow: Callable[[], PlatformUnitOfWork]
    uow_for: Callable[[str], UnitOfWork]
    ctx: Context


async def run(deps: Deps, poll_seconds: float, stop: asyncio.Event) -> None:
    """`stop` gelince elindeki işi bitirip durur."""
    next_run: dict[object, datetime] = {}
    while not stop.is_set():
        worked = False
        try:
            await run_schedule(deps, next_run)
            worked = await run_one(deps)
        except Exception as exc:  # veritabanı yoksa worker ölmez, bekler
            log.error("worker bekliyor: %s", type(exc).__name__)
        if not worked:
            try:
                await asyncio.wait_for(stop.wait(), poll_seconds)
            except TimeoutError:
                pass


async def run_schedule(deps: Deps, next_run: dict[object, datetime]) -> None:
    log_context.reset()
    for i, (every, task) in enumerate(PLATFORM_SCHEDULE):
        await _when_due(("platform", i), every, next_run, lambda task=task: task(deps.platform_uow()))
    for every, kind in TENANT_SCHEDULE:
        await _when_due(("tenant", kind), every, next_run, lambda e=every, k=kind: _enqueue(k, e, deps.platform_uow()))


async def _when_due(
    key: object, every: timedelta, next_run: dict[object, datetime], task: Callable[[], Awaitable[None]]
) -> None:
    if (now := utcnow()) < next_run.get(key, now):
        return
    next_run[key] = now + every
    try:  # biri hata verir veya takılırsa ötekiler ve sıradaki işler beklemez
        async with asyncio.timeout(_TIMEOUT):
            await task()
    except Exception as exc:
        log.error("zamanlanmış iş hatası: %s: %s", key, type(exc).__name__)


async def _enqueue(kind: JobKind, every: timedelta, uow: PlatformUnitOfWork) -> None:
    """Kurumlar tek transaction'da gezilmez; her birine iş bırakılır ve iş kendi kapsamında çalışır."""
    now = utcnow()
    period = int(now.timestamp() // every.total_seconds())
    async with uow:
        for tenant_id in await uow.tenants.list_active_ids():
            await uow.jobs.add_scheduled(kind, tenant_id, period, now)
        await uow.commit()


async def run_one(deps: Deps) -> bool:
    """Bir iş alıp çalıştırır. Sırada iş yoksa False döner."""
    uow = deps.platform_uow()
    async with uow:
        job = await uow.jobs.next_due(utcnow())
        if job is None:
            return False
        taken = job.take(utcnow())
        await uow.commit()  # satır kilidi iş süresince tutulmaz
    log_context.reset(job_id=job.id, tenant_id=job.tenant_id or "-")
    if not taken:
        log.error("iş bırakıldı: %s", job.kind)
        return True

    error = None
    try:
        async with asyncio.timeout(_TIMEOUT):
            await _handle(job, deps)
    except Exception as exc:
        error = type(exc).__name__  # hatanın metni yazılmaz; içinde adres olabilir

    async with uow:
        current = await uow.jobs.lock(job.id)
        if current is None or current.attempts != job.attempts or current.status != "pending":
            return True  # süre dolmuş, işi başka worker almış; sonucu o yazar
        if error is None:
            current.succeed()
        else:
            current.fail(error, utcnow())
            level = logging.ERROR if current.status == "failed" else logging.WARNING
            log.log(level, "iş hatası: %s deneme %s: %s", job.kind, job.attempts, error)
        await uow.commit()
    return True


async def _handle(job: Job, deps: Deps) -> None:
    if job.tenant_id is None:
        await PLATFORM_HANDLERS[job.kind](job.payload, deps.platform_uow(), deps.ctx)
    else:
        actor = Actor.system(job.tenant_id)
        await TENANT_HANDLERS[job.kind](job.payload, actor, deps.uow_for(job.tenant_id), deps.ctx)
