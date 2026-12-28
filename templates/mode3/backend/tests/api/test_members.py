import asyncio

import pytest
from sqlalchemy import text

from app.domain.attempt import INVITE_ADDRESS, INVITE_SENDER

INVITE = {"email": "Yeni@Example.com", "role": "sales"}


async def test_uye_islemleri_yalniz_yoneticiye_aciktir(sign_in):
    for role in ("sales", "manager"):
        c = await sign_in(role)
        for r in (
            await c.get("/members"),
            await c.post(f"/members/{c.user.member_id}/role", json={"role": "admin", "version": 1}),
            await c.post(f"/members/{c.user.member_id}/remove", json={"version": 1}),
            await c.get("/invitations"),
            await c.post("/invitations", json=INVITE),
            await c.delete("/invitations/x"),
        ):
            assert r.status_code == 403 and r.json()["code"] == "forbidden"


async def test_uye_listesi_alanlari_ve_sayfasi(sign_in, make_user):
    admin = await sign_in("admin")
    await make_user("sales", "zeynep@example.com")
    page = (await admin.get("/members?limit=1")).json()
    assert page["total"] == 2
    assert page["items"] == [{
        "id": admin.user.member_id, "user_id": admin.user.id, "name": "admin", "email": "admin@example.com",
        "role": "admin", "version": 1,
    }]
    assert [m["name"] for m in (await admin.get("/members?limit=1&offset=1")).json()["items"]] == ["zeynep"]


async def test_davet_eposta_gonderir_ve_yalniz_o_adres_kabul_eder(sign_in, mailer, work, db):
    admin, other = await sign_in("admin"), await sign_in(None, "baska@example.com")
    r = await admin.post("/invitations", json=INVITE)
    assert r.status_code == 201
    invitation = r.json()
    assert invitation == {"id": invitation["id"], "email": "yeni@example.com", "role": "sales"}
    await work()
    assert [(to, "Kurum A" in subject, "Kurum A" in body) for to, subject, body in mailer.sent] == [("yeni@example.com", False, True)]

    path = f"/my-invitations/{invitation['id']}/accept"
    assert (await other.get("/my-invitations")).json() == {"items": [], "total": 0}
    assert (await other.post(path)).status_code == 404
    invited = await sign_in(None, "yeni@example.com")
    assert (await invited.get("/my-invitations")).json()["items"] == [
        {"id": invitation["id"], "tenant_name": "Kurum A", "role": "sales"}
    ]
    assert (await invited.post(path)).status_code == 204
    assert (await invited.post(path)).status_code == 404  # bir kez
    r = await invited.post("/auth/switch-tenant", json={"tenant_id": "tenant-a"})
    assert r.json()["tenant"]["role"] == "sales"
    assert (await admin.get("/members")).json()["total"] == 2


async def test_bekleyen_davet_ve_uye_yeniden_davet_edilmez_suresi_dolan_edilir(sign_in, db):
    admin = await sign_in("admin")
    assert (await admin.post("/invitations", json={**INVITE, "email": "admin@example.com"})).json()["code"] == "already_member"
    first = (await admin.post("/invitations", json=INVITE)).json()
    assert (await admin.post("/invitations", json=INVITE)).json()["code"] == "invitation_pending"
    await db("UPDATE invitations SET created_at = now() - interval '8 days'")
    invited = await sign_in(None, "yeni@example.com")
    assert (await invited.get("/my-invitations")).json()["total"] == 0
    assert (await invited.post(f"/my-invitations/{first['id']}/accept")).status_code == 404
    assert (await admin.get("/invitations")).json()["total"] == 0
    assert (await admin.post("/invitations", json=INVITE)).status_code == 201


async def test_ayni_adresi_iki_kurum_davet_edebilir_ve_birbirini_gormez(sign_in):
    a, b = await sign_in("admin"), await sign_in("admin", tenant="b")
    for c in (a, b):
        assert (await c.post("/invitations", json=INVITE)).status_code == 201
        assert (await c.get("/invitations")).json()["total"] == 1


async def test_geri_alinan_davet_kabul_edilemez_ve_epostasi_gitmez(sign_in, mailer, work):
    admin, invited = await sign_in("admin"), await sign_in(None, "yeni@example.com")
    invitation = (await admin.post("/invitations", json=INVITE)).json()
    assert (await admin.delete(f"/invitations/{invitation['id']}")).status_code == 204
    await work()
    assert mailer.sent == []
    assert (await invited.post(f"/my-invitations/{invitation['id']}/accept")).status_code == 404


async def test_rol_degisikligi_acik_oturumda_hemen_gecerlidir(sign_in):
    admin, sales = await sign_in("admin"), await sign_in("sales")
    path = f"/members/{sales.user.member_id}/role"
    r = await admin.post(path, json={"role": "admin", "version": 1})
    assert r.status_code == 200 and (r.json()["role"], r.json()["version"]) == ("admin", 2)
    assert (await sales.get("/members")).status_code == 200
    assert (await admin.post(path, json={"role": "sales", "version": 1})).json()["code"] == "stale_record"


async def test_cikarilan_uyenin_erisimi_biter_diger_kurumu_surer(sign_in, make_user):
    admin, ada = await sign_in("admin"), await sign_in("sales", "ada@example.com")
    await make_user("sales", "ada@example.com", "b")
    assert (await admin.post(f"/members/{ada.user.member_id}/remove", json={"version": 1})).status_code == 204
    r = await ada.get("/contacts")
    assert r.status_code == 403 and r.json()["code"] == "tenant_not_selected"
    assert (await ada.post("/auth/switch-tenant", json={"tenant_id": "tenant-a"})).status_code == 404
    assert (await ada.post("/auth/switch-tenant", json={"tenant_id": "tenant-b"})).status_code == 200


async def test_kisisi_olan_uye_devredilmeden_cikarilamaz(sign_in, make_user):
    admin, sales = await sign_in("admin"), await sign_in("sales")
    foreigner = await make_user("sales", "b@example.com", "b")
    contact = (await sales.post("/contacts", json={"name": "Ada"})).json()
    path = f"/members/{sales.user.member_id}/remove"
    assert (await admin.post(path, json={"version": 1})).json()["code"] == "successor_required"
    for wrong in (foreigner.member_id, sales.user.member_id, "yok"):
        assert (await admin.post(path, json={"version": 1, "successor_id": wrong})).status_code == 404
    r = await admin.post(path, json={"version": 1, "successor_id": admin.user.member_id})
    assert r.status_code == 204
    after = (await admin.get(f"/contacts/{contact['id']}")).json()
    assert (after["owner_id"], after["version"]) == (admin.user.id, 2)


async def test_son_yonetici_kaldirilamaz(sign_in):
    admin = await sign_in("admin")
    await sign_in("admin", tenant="b")  # başka kurumun yöneticisi sayılmaz
    path = f"/members/{admin.user.member_id}"
    for r in (
        await admin.post(f"{path}/role", json={"role": "sales", "version": 1}),
        await admin.post(f"{path}/remove", json={"version": 1}),
    ):
        assert r.status_code == 409 and r.json()["code"] == "last_admin"


async def test_iki_yonetici_ayni_anda_birbirini_kaldiramaz(sign_in, db):
    a, b = await sign_in("admin", "a@example.com"), await sign_in("admin", "b@example.com")
    for _ in range(5):
        await asyncio.gather(
            a.post(f"/members/{b.user.member_id}/role", json={"role": "sales", "version": 1}),
            b.post(f"/members/{a.user.member_id}/role", json={"role": "sales", "version": 1}),
        )
        assert await db("SELECT count(*) FROM memberships WHERE role = 'admin'") == [(1,)]
        await db("UPDATE memberships SET role = 'admin', version = 1")


@pytest.mark.parametrize("successor", [True, False])
async def test_cikarilirken_eklenen_kisi_sahipsiz_kalmaz(sign_in, db, successor):
    admin = await sign_in("admin")
    for i in range(5):
        sales = await sign_in("sales", f"s{i}@example.com")
        body = {"version": 1, **({"successor_id": admin.user.member_id} if successor else {})}
        created, removed = await asyncio.gather(
            sales.post("/contacts", json={"name": "Ada"}),
            admin.post(f"/members/{sales.user.member_id}/remove", json=body),
        )
        assert created.status_code in (201, 403, 409) and removed.status_code in (204, 409)
    assert await db(
        "SELECT 1 FROM contacts c LEFT JOIN memberships m ON (m.tenant_id, m.user_id) = (c.tenant_id, c.owner_id) WHERE m.id IS NULL"
    ) == []


@pytest.fixture
def in_order(owner):
    """await in_order(kilit, a, b): kilit elde tutulurken a, sonra b sıraya girer; kilit bırakılınca o sırayla yürürler."""

    async def run(lock: str, first, second):
        async with owner.begin() as conn:
            await conn.execute(text(lock))
            tasks = []
            for request in (first, second):
                tasks.append(asyncio.create_task(request))
                await asyncio.sleep(0.3)
        return [r.status_code for r in await asyncio.gather(*tasks)]

    return run


LOCK = "SELECT 1 FROM tenants WHERE id = 'tenant-a' FOR UPDATE"


async def test_yetkisi_alinirken_siradaki_istegi_gecmez(in_order, sign_in, make_user, db):
    a, b, c = await sign_in("admin", "a@example.com"), await sign_in("admin", "b@example.com"), await make_user("sales", "c@example.com")
    demote = {"role": "sales", "version": 1}
    invitation = (await a.post("/invitations", json={**INVITE, "email": "z@example.com"})).json()["id"]
    for request in (
        lambda: b.post(f"/members/{c.member_id}/role", json={"role": "admin", "version": 1}),
        lambda: b.post("/invitations", json=INVITE),
        lambda: b.delete(f"/invitations/{invitation}"),
    ):
        assert await in_order(LOCK, a.post(f"/members/{b.user.member_id}/role", json=demote), request()) == [200, 403]
        await db("UPDATE memberships SET role = 'admin', version = 1 WHERE id = :id", id=b.user.member_id)
    assert await db("SELECT count(*) FROM invitations") == [(1,)]


async def test_kabul_edilen_davet_iptal_edilmis_gorunmez(in_order, sign_in, db):
    admin, invited = await sign_in("admin"), await sign_in(None, "yeni@example.com")
    path = (await admin.post("/invitations", json=INVITE)).json()["id"]
    accept, cancel = invited.post(f"/my-invitations/{path}/accept"), admin.delete(f"/invitations/{path}")
    assert await in_order(LOCK, accept, cancel) == [204, 404]
    path = (await admin.post("/invitations", json={**INVITE, "email": "z@example.com"})).json()["id"]
    other = await sign_in(None, "z@example.com")
    accept, cancel = other.post(f"/my-invitations/{path}/accept"), admin.delete(f"/invitations/{path}")
    assert await in_order(LOCK, cancel, accept) == [204, 404]
    assert await db("SELECT count(*) FROM memberships") == [(2,)]


async def test_cikarilan_uye_bekleyen_davetle_geri_donemez(sign_in, make_user, db):
    admin, member = await sign_in("admin"), await sign_in("sales", "c@example.com")
    await db(
        "INSERT INTO invitations (id, tenant_id, email, role, created_at) VALUES ('i1', 'tenant-a', 'c@example.com', 'admin', now())"
    )
    assert (await admin.post(f"/members/{member.user.member_id}/remove", json={"version": 1})).status_code == 204
    assert (await member.post("/my-invitations/i1/accept")).status_code == 404


async def test_davet_yabanciya_eposta_yagdiramaz(sign_in, mailer, work):
    a, b = await sign_in("admin"), await sign_in("admin", tenant="b")
    codes = []
    for i in range(INVITE_ADDRESS.count + 1):
        r = await (a, b)[i % 2].post("/invitations", json=INVITE)
        codes.append(r.status_code)
        if r.status_code == 201:
            await work()
            await (a, b)[i % 2].delete(f"/invitations/{r.json()['id']}")
    assert codes == [201] * INVITE_ADDRESS.count + [429]
    assert len(mailer.sent) == INVITE_ADDRESS.count
    assert (await a.post("/invitations", json={**INVITE, "email": "z@example.com"})).status_code == 201


async def test_bir_kisinin_gonderecegi_davet_sinirlidir(sign_in, db):
    admin = await sign_in("admin")
    await admin.post("/invitations", json=INVITE)
    await db("UPDATE attempts SET count = :n WHERE key LIKE 'invite-by:%'", n=INVITE_SENDER.count)
    r = await admin.post("/invitations", json={**INVITE, "email": "z@example.com"})
    assert r.status_code == 429 and r.json()["code"] == "too_many_attempts"
