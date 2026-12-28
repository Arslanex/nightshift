from app.interface.cli import app as cli

ARGS = ["create-user", "--email", "ilk@example.com", "--name", "İlk", "--role", "admin"]


async def _run(monkeypatch, runtime, password="uzun-bir-parola", args=ARGS) -> int:
    monkeypatch.setattr(cli, "read_password", lambda: password)
    return await cli.run(args, runtime.uow_factory(), runtime.hasher)


async def test_ilk_yonetici_komutla_acilir_ve_girer(monkeypatch, runtime, client, capsys):
    assert await _run(monkeypatch, runtime) == 0
    out = capsys.readouterr().out
    assert "ilk@example.com (admin)" in out and "uzun-bir-parola" not in out
    r = await client.post("/auth/login", json={"email": "ilk@example.com", "password": "uzun-bir-parola"})
    assert r.status_code == 200 and r.json()["can_manage_users"] is True


async def test_hatali_girdi_kullanici_acmaz_ve_parolayi_yazmaz(monkeypatch, runtime, db, capsys):
    assert await _run(monkeypatch, runtime, "kisa-pw") == 1
    assert await _run(monkeypatch, runtime, args=[*ARGS[:-1], "patron"]) == 1
    err = capsys.readouterr().err
    assert "password" in err and "role" in err and "kisa-pw" not in err
    assert await db("SELECT * FROM users") == []


async def test_kayitli_adres_sifirdan_farkli_kod_doner(monkeypatch, runtime, capsys):
    await _run(monkeypatch, runtime)
    assert await _run(monkeypatch, runtime) == 1
    assert "kayıtlı" in capsys.readouterr().err


async def test_iceride_kalan_yonetici_komutla_yeni_parola_alir(monkeypatch, runtime, sign_in, client, capsys):
    admin = await sign_in("admin")
    args = ["reset-password", "--email", admin.user.email.upper()]
    assert await _run(monkeypatch, runtime, "yepyeni-uzun-parola", args) == 0
    assert "yepyeni-uzun-parola" not in capsys.readouterr().out
    assert (await admin.get("/users")).status_code == 401
    r = await client.post("/auth/login", json={"email": admin.user.email, "password": "yepyeni-uzun-parola"})
    assert r.status_code == 200
    assert await _run(monkeypatch, runtime, args=["reset-password", "--email", "yok@example.com"]) == 1
    assert "bulunamadı" in capsys.readouterr().err
