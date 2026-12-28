import asyncio
import os
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


def _test_db_url() -> str:
    """Test veritabanı, kök .env'deki sunucunun `app_test` veritabanıdır; port değişirse test de izler."""
    if url := os.environ.get("APP_TEST_DATABASE_URL"):
        return url
    env = Path(__file__).resolve().parents[2] / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("APP_DATABASE_URL="):
                return line.split("=", 1)[1].strip().rsplit("/", 1)[0] + "/app_test"
    return "postgresql+asyncpg://app:app@localhost:5432/app_test"


TEST_DB = _test_db_url()
EDITOR_TOKEN = "test-editor-token"

# Testler hiçbir koşulda gerçek veritabanına ve gerçek SMTP'ye gitmez.
os.environ["APP_DATABASE_URL"] = TEST_DB
os.environ["APP_EDITOR_TOKEN"] = EDITOR_TOKEN

from app.config.settings import Settings  # noqa: E402
from app.ports import Mailer  # noqa: E402
from app.main import create_app  # noqa: E402


class FakeMailer(Mailer):
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


async def _reset() -> None:
    engine = create_async_engine(TEST_DB)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


@pytest.fixture(scope="session")
def _schema() -> None:
    """Test veritabanı her oturumda sıfırdan kurulur; eski veya yarım kalmış bir şema testi bozamaz."""
    if not TEST_DB.rsplit("/", 1)[-1].endswith("_test"):
        raise RuntimeError(f"test veritabanının adı _test ile bitmeli: {TEST_DB}")
    asyncio.run(_reset())
    command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")


@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()


@pytest.fixture
async def app(_schema, mailer):
    app = create_app(Settings(), mailer)
    async with app.state.engine.begin() as conn:
        await conn.execute(text("TRUNCATE deliveries, subscribers, issues"))
    yield app
    await app.state.engine.dispose()


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def editor() -> dict[str, str]:
    return {"Authorization": f"Bearer {EDITOR_TOKEN}"}


@pytest.fixture
def db(app):
    """Testin veritabanına doğrudan bakması için: await db("SELECT ...")"""

    async def run(sql: str, **params):
        async with app.state.engine.begin() as conn:
            result = await conn.execute(text(sql), params)
            return result.fetchall() if result.returns_rows else None

    return run
