"""Her uç iki kurumla denenir. Bu dosya korunur: gece ajanı değiştiremez. Kimlikler ve gövdeler records.py'dedir."""

import re

import pytest

from app.core.clock import utcnow
from app.core.ids import new_id
from app.domain.membership import Invitation
from app.interface.http.deps import OPEN_ROUTES, USER_ROUTES
from isolation.records import BODIES, PATH_IDS, RECORDS


@pytest.fixture
def tenant_routes(app):
    routes = {(m.upper(), p) for p, item in app.openapi()["paths"].items() for m in item}
    return sorted(routes - OPEN_ROUTES - USER_ROUTES)


@pytest.fixture
def seed(runtime, make_user):
    """await seed(a.user) → o kişinin kurumunda, ona ait, her türden birer kayıt: {tablo: kimlik}"""

    async def run(owner) -> dict[str, str]:
        tenant = owner.tenant_id.removeprefix("tenant-")
        idle = await make_user("sales", f"{new_id()}@example.com", tenant)  # kaydı olmayan üye çıkarılabilir
        uow, ids = runtime.uow_for(owner.tenant_id), {"memberships": idle.member_id}
        async with uow:
            for table, build in RECORDS.items():
                record = build(owner.tenant_id, owner.id, ids)
                uow._session.add(record)
                await uow.flush()
                ids[table] = record.id
            invitation = uow.invitations.add(
                Invitation(id=new_id(), email=f"{new_id()}@example.com", role="sales", created_at=utcnow())
            )
            ids["invitations"] = invitation.id
            await uow.commit()
        return ids

    return run


async def test_kimlik_tasiyan_her_uc_baska_kurumun_kaydina_404_doner(sign_in, seed, tenant_routes, db):
    a, b = await sign_in("admin"), await sign_in("admin", tenant="b")
    tried = 0
    for method, path in tenant_routes:
        params = re.findall(r"{(\w+)}", path)
        if not params:
            continue
        ids = await seed(a.user)
        unknown = [p for p in params if p not in PATH_IDS]
        assert not unknown, f"tests/isolation/records.py: PATH_IDS içinde {unknown} yok ({method} {path})"
        url = path
        for p in params:
            url = url.replace(f"{{{p}}}", ids[PATH_IDS[p]])
        before = [await db(f"SELECT * FROM {t} WHERE id = :i", i=i) for t, i in ids.items()]
        r = await b.request(method, url, json=BODIES.get((method, path)))
        assert r.status_code == 404, f"{method} {path}: {r.status_code} {r.text}"
        assert before == [await db(f"SELECT * FROM {t} WHERE id = :i", i=i) for t, i in ids.items()], (method, path)
        r = await a.request(method, url, json=BODIES.get((method, path)))  # kaydın kendi kurumu ulaşabiliyor
        assert r.is_success, f"{method} {path}: {r.status_code} {r.text}"
        tried += 1
    assert tried


async def test_kimliksiz_okuma_uclari_baska_kurumun_kaydini_icermez(sign_in, seed, tenant_routes):
    a, b = await sign_in("admin"), await sign_in("admin", tenant="b")
    mine, other = await seed(a.user), await seed(b.user)
    seen = ""
    for method, path in tenant_routes:
        if method != "GET" or "{" in path:
            continue
        r = await b.get(path)
        assert r.status_code == 200, (path, r.text)
        assert not [i for i in mine.values() if i in r.text], path
        seen += r.text + (await a.get(path)).text
    missing = [t for t, i in {**mine}.items() if i not in seen] + [t for t, i in other.items() if i not in seen]
    assert not missing, f"hiçbir liste ucunda görünmeyen kayıt: {missing}"


async def test_uyesi_olunmayan_kuruma_gecilemez(sign_in):
    a = await sign_in("admin")
    await sign_in("admin", tenant="b")
    answers = [await a.post("/auth/switch-tenant", json={"tenant_id": t}) for t in ("tenant-b", "tenant-yok")]
    assert {(r.status_code, r.json()["code"]) for r in answers} == {(404, "tenant_not_found")}
    assert (await a.get("/auth/session")).json()["tenant"]["name"] == "Kurum A"


async def test_iki_kurumun_uyesi_yalniz_secili_kurumu_ve_oradaki_rolunu_kullanir(sign_in, make_user, seed):
    c = await sign_in("admin", "ada@example.com")
    await make_user("sales", "ada@example.com", "b")
    a_rows = await seed(c.user)
    assert (await c.get("/members")).status_code == 200
    r = await c.post("/auth/switch-tenant", json={"tenant_id": "tenant-b"})
    assert r.json()["tenant"] == {
        "id": "tenant-b", "name": "Kurum B", "role": "sales", "can_manage_members": False, "can_archive_contacts": False,
    }
    assert (await c.get("/members")).status_code == 403
    assert (await c.get(f"/contacts/{a_rows['contacts']}")).status_code == 404
