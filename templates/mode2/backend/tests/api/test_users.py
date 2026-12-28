import asyncio

import pytest
from sqlalchemy import text

PASSWORD = "dogru-at-pil-zimba"
NEW = {"email": "Yeni@Example.com", "name": "Yeni", "role": "sales", "password": "uzun-bir-parola"}


async def test_kullanici_islemleri_yalniz_yoneticiye_aciktir(sign_in):
    for role in ("sales", "manager"):
        c = await sign_in(role)
        for r in (
            await c.get("/users"),
            await c.post("/users", json=NEW),
            await c.post(f"/users/{c.user.id}/role", json={"role": "admin", "version": 1}),
            await c.post(f"/users/{c.user.id}/deactivate", json={"version": 1}),
            await c.post(f"/users/{c.user.id}/activate", json={"version": 1}),
            await c.post(f"/users/{c.user.id}/password", json={"version": 1, "password": "yeni-uzun-parola"}),
        ):
            assert r.status_code == 403 and r.json()["code"] == "forbidden"


async def test_yonetici_kullanici_acar_ve_o_kisi_girer(sign_in, client):
    admin = await sign_in("admin")
    r = await admin.post("/users", json=NEW)
    assert r.status_code == 201
    assert set(r.json()) == {"id", "email", "name", "role", "active", "version"}  # alan eklemek bilinçli karardır
    assert r.json()["email"] == "yeni@example.com"
    assert (await admin.get("/users")).json()["total"] == 2
    assert (await client.post("/auth/login", json={"email": NEW["email"], "password": NEW["password"]})).status_code == 200


async def test_kayitli_adres_ikinci_kez_acilmaz_ve_kisa_parola_reddedilir(sign_in):
    admin = await sign_in("admin")
    await admin.post("/users", json=NEW)
    r = await admin.post("/users", json=NEW)
    assert r.status_code == 409 and r.json()["code"] == "email_taken"
    assert (await admin.post("/users", json={**NEW, "password": "kisa"})).json()["fields"][0]["field"] == "password"


async def test_rol_degisikligi_acik_oturumda_hemen_gecerlidir(sign_in):
    admin, sales = await sign_in("admin"), await sign_in("sales")
    r = await admin.post(f"/users/{sales.user.id}/role", json={"role": "admin", "version": 1})
    assert r.status_code == 200 and r.json()["version"] == 2
    assert (await sales.get("/users")).status_code == 200


async def test_devre_disi_kullanicinin_oturumu_biter_ve_yeniden_acilinca_girebilir(sign_in, client):
    admin, sales = await sign_in("admin"), await sign_in("sales")
    login = {"email": sales.user.email, "password": "dogru-at-pil-zimba"}
    r = await admin.post(f"/users/{sales.user.id}/deactivate", json={"version": 1})
    assert r.status_code == 200 and r.json()["active"] is False
    assert (await sales.get("/contacts")).status_code == 401
    assert (await client.post("/auth/login", json=login)).status_code == 401
    await admin.post(f"/users/{sales.user.id}/activate", json={"version": 2})
    assert (await sales.get("/contacts")).status_code == 401  # eski oturum geri gelmez
    assert (await client.post("/auth/login", json=login)).status_code == 200


async def test_eski_surumle_degisiklik_409_doner_olmayan_kullanici_404(sign_in):
    admin, sales = await sign_in("admin"), await sign_in("sales")
    await admin.post(f"/users/{sales.user.id}/role", json={"role": "manager", "version": 1})
    r = await admin.post(f"/users/{sales.user.id}/role", json={"role": "admin", "version": 1})
    assert r.status_code == 409 and r.json()["code"] == "stale_record"
    assert (await admin.post("/users/yok/deactivate", json={"version": 1})).status_code == 404


async def test_son_yonetici_kendini_kaldiramaz(sign_in):
    admin = await sign_in("admin")
    r = await admin.post(f"/users/{admin.user.id}/deactivate", json={"version": 1})
    assert r.status_code == 409 and r.json()["code"] == "last_admin"


async def test_iki_yonetici_ayni_anda_birbirini_kaldiramaz(sign_in, db):
    a, b = await sign_in("admin", "a@example.com"), await sign_in("admin", "b@example.com")
    for _ in range(5):
        await asyncio.gather(
            a.post(f"/users/{b.user.id}/role", json={"role": "sales", "version": 1}),
            b.post(f"/users/{a.user.id}/role", json={"role": "sales", "version": 1}),
        )
        assert await db("SELECT count(*) FROM users WHERE role = 'admin'") == [(1,)]
        await db("UPDATE users SET role = 'admin', version = 1")


async def test_yonetici_parola_sifirlar_eski_oturum_biter_giris_kilidi_kalkar(sign_in, client):
    admin, sales = await sign_in("admin"), await sign_in("sales")
    path, new = f"/users/{sales.user.id}/password", "yepyeni uzun parola "
    login = {"email": sales.user.email}
    for _ in range(11):
        last = await client.post("/auth/login", json={**login, "password": "yanlis"})
    assert last.status_code == 429
    r = await admin.post(path, json={"version": 1, "password": new})
    assert r.status_code == 200 and r.json()["version"] == 2 and new not in r.text
    assert (await sales.get("/contacts")).status_code == 401
    assert (await client.post("/auth/login", json={**login, "password": "dogru-at-pil-zimba"})).status_code == 401
    assert (await client.post("/auth/login", json={**login, "password": new})).status_code == 200
    assert (await admin.post(path, json={"version": 1, "password": new})).json()["code"] == "stale_record"
    assert (await admin.post(path, json={"version": 2, "password": "kisa"})).status_code == 422


async def test_parola_sifirlama_kapali_hesabi_acmaz(sign_in, client):
    admin, sales = await sign_in("admin"), await sign_in("sales")
    await admin.post(f"/users/{sales.user.id}/deactivate", json={"version": 1})
    r = await admin.post(f"/users/{sales.user.id}/password", json={"version": 2, "password": "yeni-uzun-parola"})
    assert r.status_code == 200 and r.json()["active"] is False
    r = await client.post("/auth/login", json={"email": sales.user.email, "password": "yeni-uzun-parola"})
    assert r.status_code == 401


@pytest.fixture
def in_order(runtime):
    """await in_order(kilit, a, b): kilit elde tutulurken a, sonra b sıraya girer; kilit bırakılınca o sırayla yürürler."""

    async def run(lock: str, first, second):
        async with runtime.engine.begin() as conn:
            await conn.execute(text(lock))
            tasks = []
            for request in (first, second):
                tasks.append(asyncio.create_task(request))
                await asyncio.sleep(0.3)
        return [r.status_code for r in await asyncio.gather(*tasks)]

    return run


async def test_yetkisi_alinirken_siradaki_istegi_gecmez(in_order, sign_in, db):
    a, b, sales = await sign_in("admin", "a@example.com"), await sign_in("admin", "b@example.com"), await sign_in("sales")
    new = {"email": "yeni@example.com", "name": "Yeni", "role": "admin", "password": "yepyeni uzun parola"}
    for request in (
        lambda: b.post("/users", json=new),
        lambda: b.post(f"/users/{sales.user.id}/role", json={"role": "admin", "version": 1}),
    ):
        lock = "SELECT 1 FROM users WHERE role = 'admin' FOR UPDATE"
        codes = await in_order(lock, a.post(f"/users/{b.user.id}/deactivate", json={"version": 1}), request())
        assert codes == [200, 403]
        assert await db("SELECT email FROM users WHERE role = 'admin' AND active") == [("a@example.com",)]
        await db("UPDATE users SET active = true, version = 1")
        assert (await b.post("/auth/login", json={"email": "b@example.com", "password": PASSWORD})).status_code == 200


async def test_degistirilen_kullanici_yoneticilerle_ayni_sirada_kilitlenir(sign_in, make_user, runtime, db):
    """Küçük kimliği beklerken büyüğünü elinde tutan istek, ters sırada bekleyenle birbirini kilitlerdi."""
    admin = await sign_in("admin")
    await make_user("sales", "ilk@example.com")
    await db("UPDATE users SET id = '0' WHERE email = 'ilk@example.com'")
    async with runtime.engine.begin() as conn:
        await conn.execute(text("SELECT 1 FROM users WHERE id = '0' FOR UPDATE"))
        waiting = asyncio.create_task(admin.post("/users/0/deactivate", json={"version": 1}))
        await asyncio.sleep(0.3)
        assert not waiting.done()
        await conn.execute(text("SELECT 1 FROM users WHERE role = 'admin' FOR UPDATE NOWAIT"))
    assert (await waiting).status_code == 200
