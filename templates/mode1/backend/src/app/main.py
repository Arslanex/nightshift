import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config.settings import Settings
from app.domain.ports import Mailer, UnitOfWork
from app.features.issues import service as issues_service
from app.infra.database.engine import make_engine, make_session_factory
from app.infra.database.uow import SqlUnitOfWork
from app.infra.email.smtp import SmtpMailer
from app.interface.http import errors
from app.interface.http.api import issues, subscribers

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, mailer: Mailer | None = None) -> FastAPI:
    """Somut nesnelerin kurulduğu tek yer. Burada hiçbir bağlantı açılmaz."""
    settings = settings or Settings()
    logging.basicConfig(level=settings.log_level)

    engine = make_engine(settings.database_url)
    sessions = make_session_factory(engine)
    mailer = mailer or SmtpMailer(
        settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.smtp_password, settings.from_email
    )

    def uow_factory() -> UnitOfWork:
        return SqlUnitOfWork(sessions)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:  # yarıda kalmış gönderim tamamlanır
            await issues_service.send_pending(uow_factory(), mailer, settings.site_url)
        except Exception:
            log.exception("başlangıç gönderimi çalışmadı; satırlar pending kaldı")
        yield
        await engine.dispose()

    app = FastAPI(title="Bülten API", lifespan=lifespan)
    app.state.engine = engine
    app.state.uow_factory = uow_factory
    app.state.mailer = mailer
    app.state.editor_token = settings.editor_token
    app.state.site_url = settings.site_url

    errors.install(app)
    app.include_router(issues.public)
    app.include_router(issues.editor)
    app.include_router(subscribers.router)
    return app
