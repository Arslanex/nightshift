import asyncio
import re

import pytest

from app.core.actor import Actor
from app.core.errors import Forbidden
from app.features.auth import service as auth
from app.workers import loop
from app.workers.handlers import Context

NEW = "yepyeni uzun parola "


@pytest.fixture
def forgot(runtime, client, mailer):
    """await forgot(adres) → isteği gönderir, worker'ı çalıştırır, giden bağlantının belirtecini döner."""
    ctx = Context(runtime.uow_factory, mailer, "https://site/")

    async def send(email: str) -> str | None:
        mailer.sent.clear()
        r = await client.post("/auth/forgot-password", json={"email": email})
        assert (r.status_code, r.content) == (204, b"")  # adres kayıtlı olsa da olmasa da aynı
        while await loop.run_one(ctx):
            pass
        return re.search(r"https://site/reset-password#(\S+)", mailer.sent[0][2])[1] if mailer.sent else None

    return send


async def _reset(client, token, password=NEW):
    return await client.post("/auth/reset-password", json={"token": token, "password": password})


async def test_baglanti_yeni_parola_verir_bir_kez_calisir(forgot, sign_in, client, mailer, db):
    sales = await sign_in("sales")
    token = await forgot("Sales@Example.com")
    assert mailer.sent[0][0] == sales.user.email
    assert token not in str(await db("SELECT * FROM password_resets")) + str(await db("SELECT * FROM jobs"))
    assert (await _reset(client, token, "kisa")).status_code == 422
    assert (await _reset(client, token)).status_code == 204
    assert (await sales.get("/contacts")).status_code == 401  # eski oturum biter
    assert (await client.post("/auth/login", json={"email": sales.user.email, "password": NEW})).status_code == 200
    r = await _reset(client, token)
    assert r.status_code == 422 and r.json()["code"] == "reset_link_invalid"


async def test_kayitsiz_ve_kapali_hesaba_eposta_gitmez(forgot, make_user, db):
    await make_user("sales", "kapali@example.com")
    await db("UPDATE users SET active = false")
    assert await forgot("yok@example.com") is None
    assert await forgot("kapali@example.com") is None


async def test_ayni_adrese_art_arda_tek_eposta_gider(forgot, make_user, client, db):
    await make_user("sales", "ada@example.com")
    for _ in range(3):
        await asyncio.gather(*(client.post("/auth/forgot-password", json={"email": "ada@example.com"}) for _ in range(3)))
    assert await db("SELECT count(*) FROM jobs") == [(1,)]
    await forgot("ada@example.com")
    await db("UPDATE password_resets SET requested_at = now() - interval '6 minutes'")
    await db("UPDATE attempts SET resets_at = now()")
    assert await forgot("ada@example.com")


async def test_suresi_dolan_kapali_hesabin_ve_eski_baglanti_gecersizdir(forgot, make_user, client, db):
    await make_user("sales", "ada@example.com")
    old = await forgot("ada@example.com")
    await db("UPDATE password_resets SET requested_at = now() - interval '61 minutes'")
    await db("UPDATE attempts SET resets_at = now()")
    assert (await _reset(client, old)).status_code == 422
    token = await forgot("ada@example.com")
    assert (await _reset(client, old)).status_code == 422
    await db("UPDATE users SET active = false")
    assert (await _reset(client, token)).status_code == 422
    await db("UPDATE users SET active = true")
    assert (await _reset(client, token)).status_code == 204


async def test_ayni_baglanti_ayni_anda_bir_kez_kullanilir(forgot, make_user, client):
    await make_user("sales", "ada@example.com")
    token = await forgot("ada@example.com")
    results = await asyncio.gather(*(_reset(client, token, f"uzun-bir-parola-{i}") for i in range(4)))
    assert sorted(r.status_code for r in results) == [204, 422, 422, 422]


async def test_parola_baska_yoldan_degisince_bekleyen_baglanti_olur(forgot, sign_in, client):
    admin, sales = await sign_in("admin"), await sign_in("sales")
    token = await forgot(sales.user.email)
    await admin.post(f"/users/{sales.user.id}/password", json={"version": 1, "password": "yoneticinin-verdigi"})
    assert (await _reset(client, token)).status_code == 422
    token = await forgot(admin.user.email)
    body = {"current_password": "dogru-at-pil-zimba", "new_password": "kendi-yeni-parolam"}
    assert (await admin.post("/auth/password", json=body)).status_code == 204
    assert (await _reset(client, token)).status_code == 422


async def test_tekrar_gelen_is_ikinci_eposta_gondermez_hata_olursa_gonderir(runtime, make_user, client, mailer, db):
    await make_user("sales", "ada@example.com")
    await client.post("/auth/forgot-password", json={"email": "ada@example.com"})
    [(reset_id,)] = await db("SELECT id FROM password_resets")

    class Broken(type(mailer)):
        async def send(self, *_):
            raise ConnectionError

    def send(with_mailer, actor=None):
        actor = actor or Actor.system()
        return auth.send_password_link(reset_id, actor, runtime.uow_factory(), with_mailer, "https://site")

    with pytest.raises(ConnectionError):
        await send(Broken())
    await send(mailer)
    await send(mailer)
    assert len(mailer.sent) == 1
    with pytest.raises(Forbidden):
        await send(mailer, Actor("x", "admin"))


async def test_yeni_istek_eldeki_baglantiyi_dusurmez_biri_kullanilinca_hepsi_biter(forgot, make_user, client, db):
    await make_user("sales", "ada@example.com")
    first = await forgot("ada@example.com")
    await db("UPDATE attempts SET resets_at = now()")
    second = await forgot("ada@example.com")
    assert first != second
    assert (await _reset(client, first)).status_code == 204
    assert (await _reset(client, second)).status_code == 422


async def test_baglanti_tarayicidaki_oturumu_kapatir_ve_hemen_yeniden_istenebilir(forgot, sign_in, make_user, db):
    other = await sign_in("admin")
    await make_user("sales", "ada@example.com")
    r = await _reset(other, await forgot("ada@example.com"))
    assert r.status_code == 204 and "__Host-session=" in r.headers["set-cookie"]
    assert await db("SELECT * FROM sessions") == []
    assert await forgot("ada@example.com") is not None
