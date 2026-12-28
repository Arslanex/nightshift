"""Somut nesnelerin kurulduğu tek yer. Ayarı yalnız bu dosya okur. Burada hiçbir bağlantı açılmaz."""

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine

from app.config.settings import Settings
from app.core import log
from app.infra.database.engine import make_engine, make_session_factory
from app.infra.database.uow import PlatformUnitOfWork, UnitOfWork
from app.infra.email.smtp import SmtpMailer
from app.infra.security.passwords import Argon2PasswordHasher
from app.ports import Mailer, PasswordHasher


@dataclass(frozen=True)
class Runtime:
    """Süreç ömürlü nesneler. Servise bütünüyle verilmez; servis yalnız ihtiyacı olanı parametre alır."""

    settings: Settings
    engine: AsyncEngine
    uow_for: Callable[[str], UnitOfWork]  # kurumun kapsamı
    platform_uow: Callable[[], PlatformUnitOfWork]
    mailer: Mailer
    hasher: PasswordHasher


def build_runtime(settings: Settings | None = None) -> Runtime:
    settings = settings or Settings()
    log.setup(settings.log_level)
    engine = make_engine(settings.database_url)
    sessions = make_session_factory(engine)
    return Runtime(
        settings=settings,
        engine=engine,
        uow_for=lambda tenant_id: UnitOfWork(sessions, tenant_id),
        platform_uow=lambda: PlatformUnitOfWork(sessions),
        mailer=SmtpMailer(
            settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.smtp_password, settings.from_email,
            settings.smtp_ca_file,
        ),
        hasher=Argon2PasswordHasher(),
    )
