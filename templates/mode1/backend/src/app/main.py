import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config.settings import Settings
from app.core.log import setup as setup_log
from app.features.issues import service as issues_service
from app.infra.database.engine import make_engine, make_session_factory
from app.infra.database.uow import UnitOfWork
from app.infra.email.smtp import SmtpMailer
from app.interface.http import errors
from app.interface.http.api import health, issues, subscribers
from app.interface.http.middleware import RequestId
from app.ports import Mailer

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, mailer: Mailer | None = None) -> FastAPI:
    """Somut nesnelerin kurulduğu tek yer. Burada hiçbir bağlantı açılmaz."""
    settings = settings or Settings()
    setup_log(settings.log_level)

    engine = make_engine(settings.database_url)
    sessions = make_session_factory(engine)
    mailer = mailer or SmtpMailer(
        settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.smtp_password, settings.from_email,
        settings.smtp_ca_file,
    )

    def uow_factory() -> UnitOfWork:
        return UnitOfWork(sessions)

    async def send_pending() -> None:
        """Yarıda kalmış gönderim tamamlanır."""
        try:
            await issues_service.send_pending(uow_factory(), mailer, settings.site_url)
        except Exception:
            log.exception("başlangıç gönderimi çalışmadı; satırlar pending kaldı")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        pending = asyncio.create_task(send_pending())  # posta sunucusu yavaşsa da uygulama açılır
        yield
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
        await engine.dispose()

    app = FastAPI(title="API", lifespan=lifespan)
    app.state.engine = engine
    app.state.uow_factory = uow_factory
    app.state.mailer = mailer
    app.state.editor_token = settings.editor_token
    app.state.site_url = settings.site_url

    app.add_middleware(RequestId)
    errors.install(app)
    app.include_router(health.router)
    app.include_router(issues.public)
    app.include_router(issues.editor)
    app.include_router(subscribers.router)
    return app
