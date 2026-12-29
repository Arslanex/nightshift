async def _draft(client, editor, title="Başlık"):
    r = await client.post("/issues", json={"title": title, "body": "Gövde"}, headers=editor)
    assert r.status_code == 201
    return r.json()


async def test_taslak_listede_ve_tekil_okumada_gorunmez(client, editor):
    draft = await _draft(client, editor)
    assert (await client.get("/issues")).json() == {"items": []}
    r = await client.get(f"/issues/{draft['id']}")
    assert r.status_code == 404 and r.json()["code"] == "issue_not_found"


async def test_yayinlanan_bulten_okunur(client, editor):
    draft = await _draft(client, editor)
    r = await client.post(f"/issues/{draft['id']}/publish", headers=editor)
    assert r.status_code == 200 and r.json()["status"] == "published"
    assert [i["id"] for i in (await client.get("/issues")).json()["items"]] == [draft["id"]]
    assert (await client.get(f"/issues/{draft['id']}")).json()["title"] == "Başlık"


async def test_yayinlanmis_bulten_ikinci_kez_yayinlanamaz(client, editor):
    draft = await _draft(client, editor)
    await client.post(f"/issues/{draft['id']}/publish", headers=editor)
    r = await client.post(f"/issues/{draft['id']}/publish", headers=editor)
    assert r.status_code == 409 and r.json()["code"] == "issue_already_published"


async def test_olmayan_bulten_yayinlanamaz(client, editor):
    r = await client.post("/issues/yok/publish", headers=editor)
    assert r.status_code == 404


async def test_editor_belirteci_olmadan_editor_uclari_401_doner(client):
    for headers in ({}, {"Authorization": "Bearer yanlis"}, {"Authorization": "test-editor-token"}):
        r = await client.post("/issues", json={"title": "t", "body": "b"}, headers=headers)
        assert r.status_code == 401 and r.json()["code"] == "editor_token_invalid"
        assert (await client.post("/issues/x/publish", headers=headers)).status_code == 401


async def test_liste_sinirlidir(client, editor):
    for i in range(3):
        draft = await _draft(client, editor, f"B{i}")
        await client.post(f"/issues/{draft['id']}/publish", headers=editor)
    assert len((await client.get("/issues?limit=2")).json()["items"]) == 2
    assert len((await client.get("/issues?limit=2&offset=2")).json()["items"]) == 1
    assert (await client.get("/issues?limit=101")).status_code == 422


async def test_issue_out_yalniz_bilinen_alanlari_tasir(client, editor):
    draft = await _draft(client, editor)
    assert set(draft) == {"id", "title", "body", "status", "published_at"}  # alan eklemek bilinçli karardır
