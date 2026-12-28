"""Migration sürecinin giriş noktası. Tabloların sahibi olan rolle bağlanır; uygulama o rolü bilmez."""

import asyncio
import importlib
import os
import pkgutil
from pathlib import Path

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

import app.domain
from app.infra.database.base import Base

HERE = Path(__file__).resolve().parent

for _m in pkgutil.iter_modules(app.domain.__path__):  # bütün kayıtlar Base.metadata'ya girsin
    importlib.import_module(f"app.domain.{_m.name}")


def _owner_url() -> str:
    if url := os.environ.get("DEPLOY_DB_OWNER_URL"):
        return url
    for line in (HERE.parents[1] / ".env").read_text().splitlines():
        if line.startswith("DEPLOY_DB_OWNER_URL="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("DEPLOY_DB_OWNER_URL yok")


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def _online() -> None:
    engine = create_async_engine(_owner_url())
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(url=_owner_url(), target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(_online())
