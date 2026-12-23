"""Migration sürecinin giriş noktası. main.py gibi, ayarı kendisi okur."""

import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from app.config.settings import Settings
from app.infra.database.models import Base


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def _online() -> None:
    engine = create_async_engine(Settings().database_url)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(url=Settings().database_url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(_online())
