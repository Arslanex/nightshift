"""Süreçlerin başladığı tek yer.

HTTP:   uvicorn app.main:create_app --factory
Komut:  python -m app.main create-user --email ... --name ... --role admin
"""

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app.bootstrap import Runtime, build_runtime
from app.interface.cli import app as cli
from app.interface.http import errors
from app.interface.http.api import auth, contacts, users
from app.interface.http.deps import require_session


def create_app(runtime: Runtime | None = None) -> FastAPI:
    runtime = runtime or build_runtime()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await runtime.engine.dispose()

    # Şema ve belge adresleri kapalıdır: oturum denetiminin dışında kalırlardı.
    app = FastAPI(
        title="API", lifespan=lifespan, dependencies=[Depends(require_session)],
        openapi_url=None, docs_url=None, redoc_url=None,
    )
    app.state.runtime = runtime

    errors.install(app)
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(contacts.router)
    return app


async def _command(argv: list[str]) -> int:
    runtime = build_runtime()
    try:
        return await cli.run(argv, runtime.uow_factory(), runtime.hasher)
    finally:
        await runtime.engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(_command(sys.argv[1:])))
