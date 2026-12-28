"""Uygulamanın veritabanı rolü süzgeci aşamaz. Bu dosya korunur: gece ajanı değiştiremez."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


async def test_rol_ayricaliksizdir_ve_hicbir_tablonun_sahibi_degildir(runtime):
    async with runtime.engine.connect() as conn:
        role = (await conn.execute(text(
            "SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = current_user"
        ))).one()
        assert tuple(role) == ("app_runtime", False, False, False, False)
        assert (await conn.scalar(text("SELECT count(*) FROM pg_class WHERE pg_get_userbyid(relowner) = current_user"))) == 0
        assert (await conn.scalar(text(
            "SELECT count(*) FROM pg_auth_members WHERE member = (SELECT oid FROM pg_roles WHERE rolname = current_user)"
        ))) == 0  # başka role geçemez


@pytest.mark.parametrize("sql", [
    "ALTER TABLE contacts DISABLE ROW LEVEL SECURITY",
    "DROP POLICY tenant_isolation ON contacts",
    "TRUNCATE contacts",
    "CREATE TABLE public.kacak (id int)",
    "SELECT * FROM alembic_version",
])
async def test_rol_korumayi_kaldiramaz(runtime, sql):
    async with runtime.engine.connect() as conn:
        with pytest.raises(DBAPIError, match="must be owner|permission denied"):
            await conn.execute(text(sql))
