"""İşin türü → use case. Burada iş kuralı yazılmaz ve kurum seçilmez; kapsamı loop.py kurar."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from app.core.actor import Actor
from app.domain.job import JobKind
from app.features.auth import service as auth
from app.features.jobs import service as jobs
from app.features.members import service as members
from app.infra.database.uow import PlatformUnitOfWork, UnitOfWork
from app.ports import Mailer


@dataclass(frozen=True)
class Context:
    mailer: Mailer
    site_url: str


async def _email_link(payload: dict[str, Any], uow: PlatformUnitOfWork, ctx: Context) -> None:
    await auth.send_link(payload["link_id"], uow, ctx.mailer, ctx.site_url)


async def _invitation(payload: dict[str, Any], actor: Actor, uow: UnitOfWork, ctx: Context) -> None:
    await members.send_invitation(payload["invitation_id"], actor, uow, ctx.mailer, ctx.site_url)


async def _clean(uow: PlatformUnitOfWork) -> None:
    await auth.delete_expired(uow)
    await jobs.delete_done(uow)


# Kuruma ait iş: UnitOfWork ve Actor o işin kurumuyla kurulmuş gelir. Yeni iş hemen her zaman buraya girer.
TENANT_HANDLERS: dict[str, Callable[[dict[str, Any], Actor, UnitOfWork, Context], Awaitable[None]]] = {
    JobKind.INVITATION: _invitation,
}

# Kuruma ait olmayan iş.
PLATFORM_HANDLERS: dict[str, Callable[[dict[str, Any], PlatformUnitOfWork, Context], Awaitable[None]]] = {
    JobKind.EMAIL_LINK: _email_link,
}

# Zamanlanmış işler. Kurum içinde çalışan iş ilk listeye girer: her dönemde her çalışan kurum için ayrı bir iş bırakılır.
# Aralık 7 günü geçmez; tekrarı önleyen kayıt o süre sonunda silinir.
TENANT_SCHEDULE: list[tuple[timedelta, JobKind]] = []
PLATFORM_SCHEDULE: list[tuple[timedelta, Callable[[PlatformUnitOfWork], Awaitable[None]]]] = [
    (timedelta(hours=1), _clean),
]
