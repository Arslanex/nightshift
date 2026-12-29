"""Süzgeci unutan sorgu bile başka kurumun satırına ulaşmaz. Tablo başına, uygulamanın rolüyle denenir.

Bu dosya korunur: gece ajanı değiştiremez. Kayıtlar records.py'dedir.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.domain.membership import Membership  # noqa: F401  (kayıtlar yüklensin)
from app.infra.database.base import Base, TenantMixin
from isolation.records import RECORDS

TABLES = sorted(m.class_.__tablename__ for m in Base.registry.mappers if issubclass(m.class_, TenantMixin))


@pytest.fixture
async def rows(runtime, make_user):
    """İki kurumda, her tabloda birer kayıt: rows[tablo] = (A'nın kimliği, B'nin kimliği)"""
    found: dict[str, list[str]] = {}
    for tenant in ("a", "b"):
        person = await make_user("admin", f"{tenant}@example.com", tenant)
        uow, ids = runtime.uow_for(person.tenant_id), {}
        async with uow:
            for table, build in RECORDS.items():
                record = build(person.tenant_id, person.id, ids)
                uow._session.add(record)
                await uow.flush()
                ids[table] = record.id
                found.setdefault(table, []).append(record.id)
            await uow.commit()
    return found


@pytest.fixture
def as_tenant(runtime):
    """Depo ve servis yokmuş gibi, çıplak SQL: await as_tenant("tenant-a", "SELECT ...")"""

    async def run(tenant_id: str | None, sql: str, **params):
        async with runtime.engine.begin() as conn:
            if tenant_id is not None:
                await conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant_id})
            result = await conn.execute(text(sql), params)
            return result.fetchall() if result.returns_rows else result.rowcount

    return run


def test_her_kurum_tablosunun_kaydi_vardir():
    assert sorted(RECORDS) == TABLES, "tests/isolation/records.py: RECORDS eksik"


@pytest.mark.parametrize("table", TABLES)
async def test_kosulsuz_sorgu_yalniz_kendi_kurumunu_gorur(rows, as_tenant, table):
    mine, other = rows[table]
    assert await as_tenant("tenant-a", f"SELECT id FROM {table}") == [(mine,)]
    assert await as_tenant("tenant-b", f"SELECT id FROM {table}") == [(other,)]
    for nobody in (None, "", "tenant-yok"):  # kapsam kurulmamışsa hiçbir satır
        assert await as_tenant(nobody, f"SELECT id FROM {table}") == []


@pytest.mark.parametrize("table", TABLES)
async def test_baska_kurumun_satiri_degistirilemez_silinemez_eklenemez(rows, as_tenant, db, table):
    mine, other = rows[table]
    before = await db(f"SELECT * FROM {table} WHERE id = :i", i=other)
    assert await as_tenant("tenant-a", f"UPDATE {table} SET id = id WHERE id = :i", i=other) == 0
    assert await as_tenant("tenant-a", f"DELETE FROM {table} WHERE id = :i", i=other) == 0
    assert await db(f"SELECT * FROM {table} WHERE id = :i", i=other) == before
    with pytest.raises(DBAPIError, match="row-level security"):
        await as_tenant("tenant-a", f"UPDATE {table} SET tenant_id = 'tenant-b' WHERE id = :i", i=mine)
    columns = [c.name for c in Base.metadata.tables[table].columns]
    values = ", ".join({"id": "'kacak'", "tenant_id": "'tenant-b'"}.get(c, c) for c in columns)
    with pytest.raises(DBAPIError, match="row-level security"):
        await as_tenant("tenant-a", f"INSERT INTO {table} ({', '.join(columns)}) SELECT {values} FROM {table}")


async def test_baska_kurumun_uyesine_kayit_baglanamaz(rows, as_tenant, db):
    [(foreigner,)] = await db("SELECT user_id FROM memberships WHERE tenant_id = 'tenant-b'")
    with pytest.raises(DBAPIError, match="foreign key"):
        await as_tenant("tenant-a", "UPDATE contacts SET owner_id = :o", o=foreigner)


async def test_kapsam_transaction_ile_biter_havuzdaki_baglantiyla_tasinmaz(runtime, rows):
    async with runtime.engine.connect() as conn:  # aynı bağlantı, art arda iki transaction
        await conn.execute(text("SELECT set_config('app.tenant_id', 'tenant-a', true)"))
        assert len((await conn.execute(text("SELECT id FROM contacts"))).all()) == 1
        await conn.commit()
        assert (await conn.execute(text("SELECT id FROM contacts"))).all() == []
    for tenant_id, i in (("tenant-a", 0), ("tenant-b", 1), ("tenant-a", 0)):
        uow = runtime.uow_for(tenant_id)
        async with uow:
            assert [c.id for c in await uow.contacts.list(limit=10)] == [rows["contacts"][i]]
