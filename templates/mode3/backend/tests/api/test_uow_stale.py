import pytest

from app.core.errors import StaleRecord
from app.domain.contact import Contact


async def test_okunduktan_sonra_degisen_kayit_kilitlenirken_409_olur(runtime, sign_in, db):
    sales = await sign_in("sales")
    contact = (await sales.post("/contacts", json={"name": "Ada"})).json()
    uow = runtime.uow_for("tenant-a")
    with pytest.raises(StaleRecord):
        async with uow:
            seen = await uow.contacts.get(contact["id"])
            await db("UPDATE contacts SET version = version + 1")
            await uow.contacts.get(seen.id, for_update=True)


async def test_gosterdigi_uye_bu_sirada_silinen_kayit_409_olur(runtime, sign_in, db):
    sales = await sign_in("sales")
    uow = runtime.uow_for("tenant-a")
    with pytest.raises(StaleRecord):
        async with uow:
            uow.contacts.add(Contact(id="1", tenant_id="tenant-a", name="Ada", owner_id=sales.user.id))
            await db("DELETE FROM memberships")
            await uow.commit()
