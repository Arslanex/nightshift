import asyncio


async def _create(client, name="Ada"):
    r = await client.post("/contacts", json={"name": name, "email": "ada@example.com"})
    assert r.status_code == 201
    return r.json()


async def test_kisi_acani_sahibi_yapar_ve_surum_tasir(sign_in):
    sales = await sign_in("sales")
    contact = await _create(sales)
    assert contact == {
        "id": contact["id"], "name": "Ada", "email": "ada@example.com",
        "owner_id": sales.user.id, "archived_at": None, "version": 1,
    }
    assert (await sales.get(f"/contacts/{contact['id']}")).json() == contact


async def test_satisci_baskasinin_kisisini_goremez_mudur_gorur(sign_in):
    ada, bob = await sign_in("sales", "ada@example.com"), await sign_in("sales", "bob@example.com")
    manager = await sign_in("manager")
    contact = await _create(ada)
    path = f"/contacts/{contact['id']}"
    for r in (
        await bob.get(path),
        await bob.put(path, json={"name": "x", "email": None, "version": 1}),
        await bob.post(f"{path}/archive", json={"version": 1}),
    ):
        assert r.status_code == 404 and r.json()["code"] == "contact_not_found"
    assert (await bob.get("/contacts")).json() == {"items": [], "total": 0}
    assert (await manager.get("/contacts")).json()["total"] == 1
    assert (await manager.get(path)).status_code == 200


async def test_satisci_kendi_kisisini_gorur_ama_arsivleyemez(sign_in):
    sales = await sign_in("sales")
    contact = await _create(sales)
    r = await sales.post(f"/contacts/{contact['id']}/archive", json={"version": 1})
    assert r.status_code == 403 and r.json()["code"] == "forbidden"


async def test_arsivlenen_listeden_duser_ve_degistirilemez(sign_in):
    manager = await sign_in("manager")
    path = f"/contacts/{(await _create(manager))['id']}"
    assert (await manager.post(f"{path}/archive", json={"version": 1})).json()["archived_at"]
    assert (await manager.get("/contacts")).json() == {"items": [], "total": 0}
    r = await manager.put(path, json={"name": "x", "email": None, "version": 2})
    assert r.status_code == 409 and r.json()["code"] == "contact_archived"


async def test_eski_surum_ve_ayni_anda_yazma_sessizce_ezilmez(sign_in):
    sales = await sign_in("sales")
    path = f"/contacts/{(await _create(sales))['id']}"
    for version in range(1, 6):
        body = {"email": None, "version": version}
        results = await asyncio.gather(*(sales.put(path, json={**body, "name": f"{n}{version}"}) for n in ("a", "b")))
        assert sorted(r.status_code for r in results) == [200, 409]
        assert {r.json().get("code") for r in results} == {None, "stale_record"}
        winner = next(r for r in results if r.status_code == 200)
        assert (await sales.get(path)).json() == winner.json()


async def test_liste_sayfalanir_ve_toplam_kapsamla_ayni_sayilir(sign_in):
    ada, bob = await sign_in("sales", "ada@example.com"), await sign_in("sales", "bob@example.com")
    for name in ("C", "A", "B"):
        await _create(ada, name)
    await _create(bob, "D")
    page = (await ada.get("/contacts?limit=2")).json()
    assert [c["name"] for c in page["items"]] == ["A", "B"] and page["total"] == 3
    assert [c["name"] for c in (await ada.get("/contacts?limit=2&offset=2")).json()["items"]] == ["C"]
