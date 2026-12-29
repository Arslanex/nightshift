from app.core.actor import Actor
from app.core.clock import utcnow
from app.core.errors import Forbidden
from app.domain import access
from app.features.jobs.schema import FailedJobOut
from app.infra.database.uow import UnitOfWork


async def retry_failed(actor: Actor, uow: UnitOfWork) -> list[FailedJobOut]:
    """Denemeleri tükenmiş işleri yeniden sıraya koyar. Dönen liste, işlerin önceki halidir."""
    if not access.can_run_system_jobs(actor):
        raise Forbidden()
    async with uow:
        jobs = await uow.jobs.list_failed()
        out = [FailedJobOut.model_validate(job) for job in jobs]
        for job in jobs:
            job.retry(utcnow())
        await uow.commit()
    return out


async def delete_done(actor: Actor, uow: UnitOfWork) -> None:
    if not access.can_run_system_jobs(actor):
        raise Forbidden()
    async with uow:
        await uow.jobs.delete_done(utcnow())
        await uow.commit()
