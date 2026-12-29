"""Kuyruğun bakımı. Bütün kurumların işlerini ilgilendirir; yalnız worker ve komut satırı çağırır."""

from app.core.clock import utcnow
from app.features.jobs.schema import FailedJobOut
from app.infra.database.uow import PlatformUnitOfWork


async def retry_failed(uow: PlatformUnitOfWork) -> list[FailedJobOut]:
    """Denemeleri tükenmiş işleri yeniden sıraya koyar. Dönen liste, işlerin önceki halidir."""
    async with uow:
        jobs = await uow.jobs.list_failed()
        out = [FailedJobOut.model_validate(job) for job in jobs]
        for job in jobs:
            job.retry(utcnow())
        await uow.commit()
    return out


async def delete_done(uow: PlatformUnitOfWork) -> None:
    async with uow:
        await uow.jobs.delete_done(utcnow())
        await uow.commit()
