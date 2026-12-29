"""Her feature için geçerli sözleşme. Bu dosya korunur: gece ajanı değiştiremez.

Bir Out'un alan listesi burada değil, o feature'ın kendi test dosyasında sabitlenir.
"""


async def test_in_tanimadigi_alani_reddeder(client, editor):
    r = await client.post("/issues", json={"title": "t", "body": "b", "status": "published"}, headers=editor)
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"
    assert r.json()["fields"][0]["field"] == "status"


async def test_in_siniri_asan_metni_reddeder(client, editor):
    r = await client.post("/issues", json={"title": "t" * 201, "body": "b"}, headers=editor)
    assert r.status_code == 422 and r.json()["fields"][0]["field"] == "title"


async def test_hata_cevabi_tek_bicimdedir(client):
    for r in (
        await client.get("/issues/yok"),
        await client.post("/issues", json={}),
        await client.post("/subscribers", json={}),
    ):
        body = r.json()
        assert set(body) <= {"code", "message", "fields"} and body["code"] and body["message"]
        assert "detail" not in body  # framework'ün varsayılan gövdesi dışarı çıkmaz


async def test_herkese_acik_cevaplarda_abone_bilgisi_yoktur(client, editor, db):
    await client.post("/subscribers", json={"email": "ada@example.com"})
    draft = (await client.post("/issues", json={"title": "t", "body": "b"}, headers=editor)).json()
    await client.post(f"/issues/{draft['id']}/publish", headers=editor)
    [(token,)] = await db("SELECT unsubscribe_token FROM subscribers")

    for path in ("/issues", f"/issues/{draft['id']}"):
        text = (await client.get(path)).text
        assert "ada@example.com" not in text and token not in text


async def test_liste_ciplak_dizi_degil_nesnedir(client):
    assert (await client.get("/issues")).json() == {"items": []}
