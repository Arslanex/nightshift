"""E-postadaki bağlantı: hesap açma ve parola yenileme."""

import asyncio
import re

import pytest

from app.features.auth import service as auth

OLD, NEW = "dogru-at-pil-zimba", "yepyeni uzun parola "


@pytest.fixture
def ask(client, mailer, work):
    """await ask("register" | "forgot-password", adres) → isteği gönderir, worker'ı çalıştırır, giden belirteci döner."""

    async def send(kind: str, email: str) -> str | None:
        mailer.sent.clear()
        r = await client.post(f"/auth/{kind}", json={"email": email})
        assert (r.status_code, r.content) == (204, b"")  # adres kayıtlı olsa da olmasa da aynı
        await work()
        found = re.search(r"https://site/(?:signup|reset-password)#(\S+)", mailer.sent[0][2]) if mailer.sent else None
        return found[1] if found else None

    return send


async def _signup(client, token, name="Ada"):
    return await client.post("/auth/signup", json={"token": token, "name": name, "password": NEW})


async def _reset(client, token, password=NEW):
    return await client.post("/auth/reset-password", json={"token": token, "password": password})


async def test_hesap_baglantiyla_acilir_ve_kurumsuz_baslar(ask, client, mailer, db):
    token = await ask("register", "Ada@Example.com")
    assert await db("SELECT * FROM users") == []  # bağlantı açılmadan hesap yoktur
    assert token not in str(await db("SELECT * FROM email_links")) + str(await db("SELECT * FROM jobs"))
    r = await _signup(client, token)
    assert r.status_code == 201
    assert (r.json()["email"], r.json()["tenant"]) == ("ada@example.com", None)
    assert (await client.get("/auth/session")).status_code == 200
    r = await _signup(client, token)
    assert r.status_code == 422 and r.json()["code"] == "link_invalid"


async def test_kayitli_adrese_baglanti_degil_uyari_gider(ask, make_user, mailer, db):
    await make_user("sales", "ada@example.com")
    assert await ask("register", "ada@example.com") is None
    assert len(mailer.sent) == 1 and "hesabınız var" in mailer.sent[0][1]
    assert await db("SELECT count(*) FROM users") == [(1,)]


async def test_yeni_parola_verir_bir_kez_calisir_ve_oturumlari_kapatir(ask, sign_in, client):
    sales = await sign_in("sales")
    token = await ask("forgot-password", "Sales@Example.com")
    assert (await _reset(client, token, "kisa")).status_code == 422
    assert (await _reset(client, token)).status_code == 204
    assert (await sales.get("/contacts")).status_code == 401
    assert (await client.post("/auth/login", json={"email": sales.user.email, "password": NEW})).status_code == 200
    assert (await _reset(client, token)).json()["code"] == "link_invalid"


async def test_kayitsiz_adrese_parola_epostasi_gitmez(ask, mailer):
    await ask("forgot-password", "yok@example.com")
    assert mailer.sent == []


async def test_bir_amacin_baglantisi_otekinde_calismaz(ask, client, make_user):
    await make_user("sales", "ada@example.com")
    assert (await _signup(client, await ask("forgot-password", "ada@example.com"))).status_code == 422
    assert (await _reset(client, await ask("register", "yeni@example.com"))).status_code == 422


@pytest.mark.parametrize("kind", ["register", "forgot-password"])
async def test_art_arda_tek_eposta_gider_ve_eski_baglanti_gecersizdir(ask, make_user, client, db, kind):
    if kind == "forgot-password":
        await make_user("sales", "ada@example.com")
    use = _signup if kind == "register" else _reset
    await asyncio.gather(*(client.post(f"/auth/{kind}", json={"email": "ada@example.com"}) for _ in range(3)))
    assert await db("SELECT count(*) FROM jobs") == [(1,)]
    await db("UPDATE email_links SET requested_at = now() - interval '6 minutes'")
    await db("UPDATE attempts SET resets_at = now()")
    old = await ask(kind, "ada@example.com")
    await db("UPDATE email_links SET requested_at = now() - interval '61 minutes'")
    await db("UPDATE attempts SET resets_at = now()")
    assert (await use(client, old)).status_code == 422
    token = await ask(kind, "ada@example.com")
    assert (await use(client, old)).status_code == 422
    assert (await use(client, token)).is_success


async def test_ayni_baglanti_ayni_anda_bir_kez_kullanilir(ask, make_user, new_client):
    await make_user("sales", "ada@example.com")
    for kind, use in (("forgot-password", _reset), ("register", _signup)):
        token = await ask(kind, "ada@example.com" if use is _reset else "yeni@example.com")
        results = await asyncio.gather(*(use(new_client(), token) for _ in range(4)))
        assert sorted(r.is_success for r in results) == [False, False, False, True], kind
        assert {r.status_code for r in results if not r.is_success} == {422}


async def test_parola_oturumdan_degisince_bekleyen_baglanti_olur(ask, sign_in, client):
    sales = await sign_in("sales")
    token = await ask("forgot-password", sales.user.email)
    await sales.post("/auth/password", json={"current_password": OLD, "new_password": NEW})
    assert (await _reset(client, token)).status_code == 422


async def test_tekrar_gelen_is_ikinci_eposta_gondermez_hata_olursa_gonderir(runtime, client, mailer, db):
    await client.post("/auth/register", json={"email": "ada@example.com"})
    [(link_id,)] = await db("SELECT id FROM email_links")

    class Broken(type(mailer)):
        async def send(self, *_):
            raise ConnectionError

    def send(with_mailer):
        return auth.send_link(link_id, runtime.platform_uow(), with_mailer, "https://site")

    with pytest.raises(ConnectionError):
        await send(Broken())
    await send(mailer)
    await send(mailer)
    assert len(mailer.sent) == 1


async def test_yeni_istek_eldeki_baglantiyi_dusurmez_biri_kullanilinca_hepsi_biter(ask, client, db):
    first = await ask("register", "ada@example.com")
    await db("UPDATE attempts SET resets_at = now()")
    second = await ask("register", "ada@example.com")
    assert first != second
    assert (await _signup(client, first)).status_code == 201
    assert (await _signup(client, second)).status_code == 422


async def test_parola_baglantisi_tarayicidaki_oturumu_kapatir_ve_hemen_yeniden_istenebilir(ask, sign_in, make_user, db):
    other = await sign_in("admin")
    await make_user("sales", "ada@example.com")
    r = await _reset(other, await ask("forgot-password", "ada@example.com"))
    assert r.status_code == 204 and "__Host-session=" in r.headers["set-cookie"]
    assert await db("SELECT * FROM sessions") == []
    assert await ask("forgot-password", "ada@example.com") is not None


async def test_ayni_adresin_iki_baglantisi_ayni_anda_kullanilirsa_biri_gecer(ask, client, db):
    for i in range(8):
        email = f"u{i}@example.com"
        first = await ask("register", email)
        await db("UPDATE attempts SET resets_at = now()")
        second = await ask("register", email)
        results = await asyncio.gather(_signup(client, first), _signup(client, second))
        assert sorted(r.status_code for r in results) == [201, 422]
