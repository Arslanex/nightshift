"""Süreçlerin başladığı tek yer.

HTTP:   uvicorn app.main:create_app --factory
Worker: python -m app.main worker
Komut:  python -m app.main suspend-tenant <kurum>
"""

import asyncio
import signal
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app.bootstrap import Runtime, build_runtime
from app.interface.cli import app as cli
from app.interface.http import errors
from app.interface.http.api import auth, contacts, health, members, tenants
from app.interface.http.deps import require_level
from app.interface.http.middleware import RequestId
from app.workers import loop
from app.workers.handlers import Context


def create_app(runtime: Runtime | None = None) -> FastAPI:
    runtime = runtime or build_runtime()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await runtime.engine.dispose()

    # Şema ve belge adresleri kapalıdır: oturum denetiminin dışında kalırlardı.
    app = FastAPI(
        title="API", lifespan=lifespan, dependencies=[Depends(require_level)],
        openapi_url=None, docs_url=None, redoc_url=None,
    )
    app.state.runtime = runtime
    app.add_middleware(RequestId)

    errors.install(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(tenants.router)
    app.include_router(members.router)
    app.include_router(contacts.router)
    return app


async def _worker(runtime: Runtime) -> None:
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    deps = loop.Deps(runtime.platform_uow, runtime.uow_for, Context(runtime.mailer, runtime.settings.site_url))
    await loop.run(deps, runtime.settings.worker_poll_seconds, stop)


async def _command(argv: list[str]) -> int:
    runtime = build_runtime()
    try:
        if argv == ["worker"]:
            await _worker(runtime)
            return 0
        return await cli.run(argv, runtime.platform_uow())
    finally:
        await runtime.engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(_command(sys.argv[1:])))
