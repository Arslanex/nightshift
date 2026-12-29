import asyncio
import dataclasses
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
PASSWORD = "dogru-at-pil-zimba"

# Testler hiçbir koşulda gerçek veritabanına ve gerçek SMTP'ye gitmez.
os.environ["APP_DATABASE_URL"] = TEST_DB

from app.bootstrap import build_runtime  # noqa: E402
from app.core.actor import Actor  # noqa: E402
from app.features.users import service as users  # noqa: E402
from app.features.users.schema import CreateUserIn  # noqa: E402
from app.infra.security.passwords import Argon2PasswordHasher  # noqa: E402
from app.main import create_app  # noqa: E402
from app.ports import Mailer  # noqa: E402

# Gerçek Argon2, en düşük maliyetle: testler hızlı kalır, özet biçimi aynıdır.
HASHER = Argon2PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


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
async def runtime(_schema, mailer):
    runtime = dataclasses.replace(build_runtime(), mailer=mailer, hasher=HASHER)
    async with runtime.engine.begin() as conn:
        tables = await conn.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        names = ", ".join(t for t in tables if t != "alembic_version")
        await conn.execute(text(f"TRUNCATE {names}"))
    yield runtime
    await runtime.engine.dispose()


@pytest.fixture
def app(runtime):
    return create_app(runtime)


@pytest.fixture
async def new_client(app):
    """Her çağrı ayrı bir tarayıcı gibidir: çerezi kendine aittir. Adres https'tir; oturum çerezi yalnız öyle gider."""
    opened: list[httpx.AsyncClient] = []

    def make() -> httpx.AsyncClient:
        opened.append(httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test"))
        return opened[-1]

    yield make
    for c in opened:
        await c.aclose()


@pytest.fixture
def client(new_client):
    """Oturumsuz istemci."""
    return new_client()


@pytest.fixture
def make_user(runtime):
    """await make_user("sales", "ada@example.com") → UserOut. Parolası PASSWORD'dür."""

    async def make(role: str, email: str):
        data = CreateUserIn(email=email, name=email.split("@")[0], role=role, password=PASSWORD)
        return await users.create(data, Actor.system(), runtime.uow_factory(), runtime.hasher)

    return make


@pytest.fixture
def sign_in(new_client, make_user):
    """await sign_in("sales") → o rolde yeni bir kullanıcıyla oturum açmış istemci; kullanıcı `.user` alanındadır."""

    async def enter(role: str, email: str | None = None) -> httpx.AsyncClient:
        user = await make_user(role, email or f"{role}@example.com")
        c = new_client()
        r = await c.post("/auth/login", json={"email": user.email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        c.user = user
        return c

    return enter


@pytest.fixture
def db(runtime):
    """Testin veritabanına doğrudan bakması için: await db("SELECT ...")"""

    async def run(sql: str, **params):
        async with runtime.engine.begin() as conn:
            result = await conn.execute(text(sql), params)
            return result.fetchall() if result.returns_rows else None

    return run
