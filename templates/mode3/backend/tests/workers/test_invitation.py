import pytest

from app.core.actor import Actor
from app.core.errors import Forbidden
from app.features.members import service as members


async def test_davet_epostasi_bir_kez_gider_baska_kurumun_daveti_gonderilemez(runtime, sign_in, mailer, db):
    admin = await sign_in("admin")
    await sign_in("admin", tenant="b")
    await admin.post("/invitations", json={"email": "yeni@example.com", "role": "sales"})
    [(invitation_id,)] = await db("SELECT id FROM invitations")

    async def send(tenant_id, actor=None):
        actor = actor or Actor.system(tenant_id)
        await members.send_invitation(invitation_id, actor, runtime.uow_for(tenant_id), mailer, "https://site")

    await send("tenant-b")
    assert mailer.sent == []
    await send("tenant-a")
    await send("tenant-a")
    assert len(mailer.sent) == 1
    with pytest.raises(Forbidden):
        await send("tenant-a", Actor("x", "tenant-a", "admin"))
