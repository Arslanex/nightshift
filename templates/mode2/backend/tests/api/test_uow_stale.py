import pytest

from app.core.errors import StaleRecord


async def test_okunduktan_sonra_degisen_kayit_kilitlenirken_409_olur(runtime, make_user, db):
    user = await make_user("sales", "ada@example.com")
    uow = runtime.uow_factory()
    with pytest.raises(StaleRecord):
        async with uow:
            seen = await uow.users.get(user.id)
            await db("UPDATE users SET version = version + 1")
            await uow.users.get(seen.id, for_update=True)
