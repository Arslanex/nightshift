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


def _test_db_url(key: str) -> str:
    """Test veritabanı, kök .env'deki sunucunun `app_test` veritabanıdır; port değişirse test de izler."""
    for line in (Path(__file__).resolve().parents[2] / ".env").read_text().splitlines():
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1].strip().rsplit("/", 1)[0] + "/app_test"
    raise RuntimeError(f"{key} kök .env içinde yok")


# Uygulama testte de canlıdaki rolüyle bağlanır; sahip rolü yalnız kurulum ve bakmak içindir.
os.environ["APP_DATABASE_URL"] = _test_db_url("APP_DATABASE_URL")
OWNER_DB = os.environ["DEPLOY_DB_OWNER_URL"] = _test_db_url("DEPLOY_DB_OWNER_URL")
PASSWORD = "dogru-at-pil-zimba"

from app.bootstrap import build_runtime  # noqa: E402
from app.core.clock import utcnow  # noqa: E402
from app.core.ids import new_id  # noqa: E402
from app.domain.membership import Membership  # noqa: E402
from app.domain.tenant import Tenant  # noqa: E402
from app.domain.user import User  # noqa: E402
from app.infra.security.passwords import Argon2PasswordHasher  # noqa: E402
from app.main import create_app  # noqa: E402
from app.ports import Mailer  # noqa: E402
from app.workers import loop  # noqa: E402
from app.workers.handlers import Context  # noqa: E402

# Gerçek Argon2, en düşük maliyetle: testler hızlı kalır, özet biçimi aynıdır.
HASHER = Argon2PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


class FakeMailer(Mailer):
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


async def _reset() -> None:
    engine = create_async_engine(OWNER_DB)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


@pytest.fixture(scope="session")
def _schema() -> None:
    """Test veritabanı her oturumda sıfırdan kurulur; eski veya yarım kalmış bir şema testi bozamaz."""
    asyncio.run(_reset())
    command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")


@pytest.fixture
async def owner(_schema):
    """Tabloların sahibi. Kurum süzgecini aşar; yalnız temizlik ve sonuca bakmak için."""
    engine = create_async_engine(OWNER_DB)
    yield engine
    await engine.dispose()


@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()


@pytest.fixture
async def runtime(owner, mailer):
    runtime = dataclasses.replace(build_runtime(), mailer=mailer, hasher=HASHER)
    async with owner.begin() as conn:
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


@dataclasses.dataclass(frozen=True)
class Person:
    id: str
    email: str
    tenant_id: str | None = None
    member_id: str | None = None


@pytest.fixture
def make_user(runtime):
    """await make_user("sales", "ada@example.com", "b") → B kurumunun üyesi. Rol None ise hiçbir kuruma üye değildir.

    Aynı adresle ikinci çağrı, aynı kişiyi başka kuruma da üye yapar. Parolası PASSWORD'dür.
    """

    async def make(role: str | None, email: str, tenant: str = "a") -> Person:
        uow, now = runtime.platform_uow(), utcnow()
        async with uow:
            user = await uow.users.get_by_email(email) or uow.users.add(
                User(
                    id=new_id(), email=email, name=email.split("@")[0], created_at=now,
                    password_hash=await runtime.hasher.hash(PASSWORD),
                )
            )
            if role is None:
                await uow.commit()
                return Person(user.id, email)
            if await uow.tenants.get(f"tenant-{tenant}") is None:
                uow.tenants.add(Tenant(id=f"tenant-{tenant}", name=f"Kurum {tenant.upper()}", created_at=now))
            await uow.flush()
            member = uow.memberships.add(
                Membership(id=new_id(), tenant_id=f"tenant-{tenant}", user_id=user.id, role=role)
            )
            await uow.commit()
        return Person(user.id, email, member.tenant_id, member.id)

    return make


@pytest.fixture
def sign_in(new_client, make_user):
    """await sign_in("sales", tenant="b") → B kurumunda o rolde oturum açmış istemci; kişi `.user` alanındadır."""

    async def enter(role: str | None, email: str | None = None, tenant: str = "a") -> httpx.AsyncClient:
        suffix = "" if tenant == "a" else f"-{tenant}"
        user = await make_user(role, email or f"{role}{suffix}@example.com", tenant)
        c = new_client()
        r = await c.post("/auth/login", json={"email": user.email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        c.user = user
        return c

    return enter


@pytest.fixture
def work(runtime):
    """await work() → worker'ın sırada bekleyen bütün işleri yapması."""

    async def run() -> None:
        deps = loop.Deps(runtime.platform_uow, runtime.uow_for, Context(runtime.mailer, "https://site/"))
        while await loop.run_one(deps):
            pass

    return run


@pytest.fixture
def db(owner):
    """Testin veritabanına doğrudan, bütün kurumlara bakması için: await db("SELECT ...")"""

    async def run(sql: str, **params):
        async with owner.begin() as conn:
            result = await conn.execute(text(sql), params)
            return result.fetchall() if result.returns_rows else None

    return run
