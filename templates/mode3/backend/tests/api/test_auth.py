import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.domain.login_attempt import MAX_ATTEMPTS
from app.features.auth import service
from app.features.auth.schema import LoginIn

PASSWORD = "dogru-at-pil-zimba"


async def _login(client, email="ada@example.com", password=PASSWORD):
    return await client.post("/auth/login", json={"email": email, "password": password})


async def test_giris_oturum_acar_ve_cerez_korumalidir(client, make_user, db):
    user = await make_user("sales", "ada@example.com")
    r = await _login(client, " Ada@Example.com ")
    assert r.status_code == 200
    assert r.json() == {
        "user_id": user.id, "name": "ada", "email": "ada@example.com", "tenant": {
            "id": "tenant-a", "name": "Kurum A", "role": "sales", "can_manage_members": False, "can_archive_contacts": False,
        },
    }
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie and "max-age=43200" in cookie
    token = client.cookies["session"]
    assert token not in r.text
    assert token not in str(await db("SELECT * FROM sessions"))  # veritabanında yalnız özeti durur
    assert (await client.get("/auth/session")).json() == r.json()


async def test_hatali_giris_nedenini_soylemez(client, make_user):
    await make_user("sales", "ada@example.com")
    answers = [
        await _login(client, password="yanlis"),
        await _login(client, email="yok@example.com"),
    ]
    assert {(r.status_code, r.text) for r in answers} == {(401, answers[0].text)}
    assert answers[0].json()["code"] == "login_invalid" and "set-cookie" not in answers[0].headers


async def test_paroladaki_bosluk_kirpilmaz(client, make_user):
    await make_user("sales", "ada@example.com")
    assert (await _login(client, password=f" {PASSWORD} ")).status_code == 401


@pytest.mark.parametrize("email", ["ada@example.com", "yok@example.com"])
async def test_cok_deneme_dogru_parolayla_da_durdurulur(client, make_user, db, email):
    await make_user("sales", "ada@example.com")
    for _ in range(MAX_ATTEMPTS):
        assert (await _login(client, email, "yanlis")).status_code == 401
    r = await _login(client, email)
    assert r.status_code == 429 and r.json()["code"] == "too_many_attempts"
    await db("UPDATE login_attempts SET started_at = now() - interval '16 minutes'")
    assert (await _login(client, email)).status_code == (200 if email.startswith("ada") else 401)


async def test_ayni_anda_gelen_denemeler_siniri_asamaz(client, make_user):
    await make_user("sales", "ada@example.com")
    results = await asyncio.gather(*(_login(client, password="yanlis") for _ in range(MAX_ATTEMPTS + 5)))
    assert sorted(r.status_code for r in results) == [401] * MAX_ATTEMPTS + [429] * 5


async def test_basarili_giris_sayaci_sifirlar(client, make_user, db):
    await make_user("sales", "ada@example.com")
    await _login(client, password="yanlis")
    await _login(client)
    assert await db("SELECT * FROM login_attempts") == []


async def test_cikis_oturumu_siler_ve_cerez_yeniden_kullanilamaz(sign_in, client):
    ada = await sign_in("sales")
    token = ada.cookies["session"]
    assert (await ada.post("/auth/logout")).status_code == 204
    assert "session" not in ada.cookies
    assert (await client.get("/auth/session", headers={"Cookie": f"session={token}"})).status_code == 401


async def test_suresi_dolan_oturum_gecersizdir(sign_in, db):
    ada = await sign_in("sales")
    await db("UPDATE sessions SET expires_at = :t", t=datetime.now(timezone.utc) - timedelta(seconds=1))
    assert (await ada.get("/auth/session")).status_code == 401


async def test_parola_degisince_diger_oturumlar_kapanir(sign_in, new_client):
    ada = await sign_in("sales", "ada@example.com")
    other = new_client()
    await _login(other)
    body = {"current_password": "yanlis", "new_password": "yepyeni-bir-parola"}
    r = await ada.post("/auth/password", json=body)
    assert r.status_code == 422 and r.json()["code"] == "password_wrong"
    assert (await ada.post("/auth/password", json={**body, "current_password": PASSWORD, "new_password": "kisa"})).status_code == 422

    assert (await ada.post("/auth/password", json={**body, "current_password": PASSWORD})).status_code == 204
    assert (await ada.get("/auth/session")).status_code == 200
    assert (await other.get("/auth/session")).status_code == 401
    assert (await _login(other)).status_code == 401
    assert (await _login(other, password="yepyeni-bir-parola")).status_code == 200


async def test_parola_dogrulanirken_degisen_parola_oturum_acamaz(runtime, make_user, db):
    await make_user("sales", "ada@example.com")

    class Slow:
        async def verify(self, password, hashed):
            ok = await runtime.hasher.verify(password, hashed)
            await db("UPDATE users SET password_hash = 'yeni'")
            return ok

    with pytest.raises(service.LoginInvalid):
        await service.login(LoginIn(email="ada@example.com", password=PASSWORD), runtime.platform_uow(), Slow(), 1)
    assert await db("SELECT * FROM sessions") == []


async def test_tek_kurumlu_dogrudan_girer_cok_kurumlu_secer(client, make_user, sign_in):
    await make_user("sales", "ada@example.com", "a")
    assert (await _login(client)).json()["tenant"]["name"] == "Kurum A"
    await make_user("admin", "ada@example.com", "b")
    assert (await _login(client)).json()["tenant"] is None
    assert (await client.get("/contacts")).json()["code"] == "tenant_not_selected"
    r = await client.post("/auth/switch-tenant", json={"tenant_id": "tenant-b"})
    assert r.status_code == 200 and r.json()["tenant"]["role"] == "admin"
    assert (await client.get("/auth/session")).json() == r.json()


async def test_durdurulmus_kurum_secilemez_ve_oturumda_gorunmez(sign_in, db):
    ada = await sign_in("admin")
    await db("UPDATE tenants SET status = 'suspended'")
    assert (await ada.get("/auth/session")).json()["tenant"] is None
    r = await ada.post("/auth/switch-tenant", json={"tenant_id": "tenant-a"})
    assert r.status_code == 403 and r.json()["code"] == "tenant_suspended"
