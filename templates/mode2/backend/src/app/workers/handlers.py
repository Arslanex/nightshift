"""İşin türü → use case. Burada iş kuralı yazılmaz; her use case Actor.system() ile çağrılır."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from app.core.actor import Actor
from app.domain.job import JobKind
from app.features.auth import service as auth
from app.features.jobs import service as jobs
from app.infra.database.uow import UnitOfWork
from app.ports import Mailer


@dataclass(frozen=True)
class Context:
    """Worker'ın use case'lere verebildikleri. main.py kurar."""

    uow_factory: Callable[[], UnitOfWork]
    mailer: Mailer
    site_url: str


async def _password_link(payload: dict[str, Any], ctx: Context) -> None:
    await auth.send_password_link(payload["reset_id"], Actor.system(), ctx.uow_factory(), ctx.mailer, ctx.site_url)


async def _clean(ctx: Context) -> None:
    await auth.delete_expired(Actor.system(), ctx.uow_factory())
    await jobs.delete_done(Actor.system(), ctx.uow_factory())


HANDLERS: dict[str, Callable[[dict[str, Any], Context], Awaitable[None]]] = {
    JobKind.PASSWORD_LINK: _password_link,
}

# Zamanlanmış işler: aralık ve iş. Worker açılınca bir kez, sonra her aralıkta çalışır; iki kez çalışmak zarar vermemeli.
SCHEDULE: list[tuple[timedelta, Callable[[Context], Awaitable[None]]]] = [
    (timedelta(hours=1), _clean),
]
