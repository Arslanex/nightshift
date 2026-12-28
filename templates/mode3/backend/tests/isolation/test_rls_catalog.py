"""Her tablo ya kapalı platform listesindedir ya da kurum korumasını taşır. Bu dosya korunur: gece ajanı değiştiremez."""

from app.domain.membership import Membership  # noqa: F401  (kayıtlar yüklensin)
from app.infra.database.base import Base, PlatformRepository, Repository, TenantMixin

# Kurum bilinmeden okunması gereken tablolar. Buraya ad eklemek, o tabloyu veritabanı korumasının dışına almaktır.
PLATFORM = {"users", "sessions", "tenants", "memberships", "invitations", "login_attempts", "email_links", "jobs"}

TENANT_TABLES = """
    SELECT c.relname, c.oid, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c
    WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
      AND c.relname <> 'alembic_version' AND c.relname <> ALL (:platform)
"""
SCOPE = "((tenant_id)::text = NULLIF(current_setting('app.tenant_id'::text, true), ''::text))"


async def _tenant_tables(db):
    return await db(TENANT_TABLES, platform=sorted(PLATFORM))


async def test_kurum_tablolari_zorlanmis_satir_guvenligi_tasir(db):
    tables = await _tenant_tables(db)
    assert tables
    for name, _, enabled, forced in tables:
        policies = await db(
            "SELECT permissive, cmd, roles::text, qual, with_check FROM pg_policies WHERE tablename = :t", t=name
        )
        assert enabled and forced, f"{name}: migration'da protect_tenant_table çağrılmamış"
        assert policies == [("PERMISSIVE", "ALL", "{public}", SCOPE, SCOPE)], name


async def test_kurum_tablosunun_anahtarlari_ve_indeksi_kurumla_baslar(db):
    for name, oid, *_ in await _tenant_tables(db):
        columns = dict(await db("SELECT attnum, attname FROM pg_attribute WHERE attrelid = :o AND attnum > 0", o=oid))
        nullable = await db("SELECT 1 FROM pg_attribute WHERE attrelid = :o AND attname = 'tenant_id' AND NOT attnotnull", o=oid)
        assert "tenant_id" in columns.values() and not nullable, name
        for kind, keys, target in await db(
            "SELECT contype::text, conkey, confrelid::regclass::text FROM pg_constraint WHERE conrelid = :o", o=oid
        ):
            has_tenant = "tenant_id" in [columns[k] for k in keys or []]
            if kind == "f":
                assert has_tenant, f"{name} → {target}: yabancı anahtar tenant_id taşımıyor; başka kurumun kaydına bağlanabilir"
            if kind == "u":
                assert has_tenant, f"{name}: tekillik kurumlar arası; başka kurumun değerini ele verir"
        first = {columns.get(k[0]) for (k,) in await db("SELECT indkey::int2[] FROM pg_index WHERE indrelid = :o", o=oid)}
        assert "tenant_id" in first, f"{name}: tenant_id ile başlayan indeks yok"


async def test_kurum_korumasini_asan_gorunum_ve_fonksiyon_yoktur(db):
    assert await db("SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind IN ('v', 'm')") == []
    assert await db("SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace AND prosecdef") == []


def _repositories(base):
    for cls in base.__subclasses__():
        yield from _repositories(cls)
        if getattr(cls, "model", None):
            yield cls


def test_platform_deposu_kosulsuz_okuma_acmaz_kurum_deposu_kurum_tablosunadir():
    tables = {m.class_.__tablename__: m.class_ for m in Base.registry.mappers}
    assert {n for n, m in tables.items() if not issubclass(m, TenantMixin)} == PLATFORM
    platform = {r.model.__tablename__ for r in _repositories(PlatformRepository)}
    tenant = {r.model.__tablename__ for r in _repositories(Repository)}
    assert platform == PLATFORM and tenant == set(tables) - PLATFORM
