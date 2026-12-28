from app.interface.cli import app as cli


async def test_durdurulan_kurumun_uyeleri_giremez_isleri_bekler(runtime, sign_in, mailer, work, capsys):
    a, b = await sign_in("admin"), await sign_in("admin", tenant="b")
    for c in (a, b):
        await c.post("/invitations", json={"email": "yeni@example.com", "role": "sales"})
    assert await cli.run(["suspend-tenant", "tenant-a"], runtime.platform_uow()) == 0
    assert (await a.get("/contacts")).json()["code"] == "tenant_suspended"
    assert (await b.get("/contacts")).status_code == 200
    await work()
    assert ["Kurum B" in m[2] for m in mailer.sent] == [True]

    assert await cli.run(["resume-tenant", "tenant-a"], runtime.platform_uow()) == 0
    assert (await a.get("/contacts")).status_code == 200
    await work()
    assert len(mailer.sent) == 2
    await cli.run(["list-tenants"], runtime.platform_uow())
    assert "tenant-a  active  Kurum A" in capsys.readouterr().out


async def test_olmayan_kurum_hata_verir(runtime, capsys):
    assert await cli.run(["suspend-tenant", "yok"], runtime.platform_uow()) == 1
    assert "bulunamadı" in capsys.readouterr().err
