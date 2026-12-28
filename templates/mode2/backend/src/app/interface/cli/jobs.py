import argparse
from collections.abc import Callable

from app.core.actor import Actor
from app.features.jobs import service
from app.infra.database.uow import UnitOfWork
from app.ports import PasswordHasher


def add_parsers(commands: argparse._SubParsersAction) -> None:
    retry = commands.add_parser("retry-failed-jobs", help="denemeleri tükenmiş arka plan işlerini yeniden sıraya koyar")
    retry.set_defaults(handler=retry_failed)


async def retry_failed(
    args: argparse.Namespace, uow: UnitOfWork, hasher: PasswordHasher, read_password: Callable[[], str]
) -> None:
    jobs = await service.retry_failed(Actor.system(), uow)
    for job in jobs:
        print(f"{job.kind} {job.id}: {job.error}")
    print(f"{len(jobs)} iş yeniden sıraya kondu")
