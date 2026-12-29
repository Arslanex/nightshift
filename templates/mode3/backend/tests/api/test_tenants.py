from app.domain.attempt import TENANT


async def test_kurum_acan_yoneticisi_olur_ve_secince_girer(sign_in):
    ada = await sign_in(None, "ada@example.com")
    assert (await ada.get("/tenants")).json() == {"items": [], "total": 0}
    r = await ada.post("/tenants", json={"name": "Yeni Kurum"})
    assert r.status_code == 201
    tenant = r.json()
    assert tenant == {"id": tenant["id"], "name": "Yeni Kurum", "status": "active"}  # alan eklemek bilinçli karardır
    assert (await ada.get("/contacts")).json()["code"] == "tenant_not_selected"
    r = await ada.post("/auth/switch-tenant", json={"tenant_id": tenant["id"]})
    assert r.json()["tenant"]["can_manage_members"] is True
    assert (await ada.get("/contacts")).json() == {"items": [], "total": 0}


async def test_yalniz_uyesi_olunan_kurumlar_listelenir(sign_in, make_user):
    ada = await sign_in("admin", "ada@example.com")
    await make_user("sales", "ada@example.com", "b")
    await make_user("sales", "bob@example.com", "c")
    assert [t["name"] for t in (await ada.get("/tenants")).json()["items"]] == ["Kurum A", "Kurum B"]


async def test_kurum_adi_baglanti_tasimaz_ve_acilan_kurum_sinirlidir(sign_in):
    ada = await sign_in(None, "ada@example.com")
    for name in ("Hesabınız kapanıyor: https://evil.example/giris", "evil.example/giris", "www.evil.example", "a\nb"):
        assert (await ada.post("/tenants", json={"name": name})).status_code == 422
    for i in range(TENANT.count):
        assert (await ada.post("/tenants", json={"name": f"Örnek.com A.Ş. {i}"})).status_code == 201
    assert (await ada.post("/tenants", json={"name": "Fazla"})).status_code == 429
