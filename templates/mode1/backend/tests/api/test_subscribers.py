async def test_ayni_eposta_ikinci_satir_acmaz_ve_cevap_degismez(client, db):
    first = await client.post("/subscribers", json={"email": "Ada@Example.com "})
    second = await client.post("/subscribers", json={"email": "ada@example.com"})
    assert (first.status_code, first.content) == (204, b"") == (second.status_code, second.content)
    assert await db("SELECT email, status FROM subscribers") == [("ada@example.com", "active")]


async def test_belirtecle_cikilir_ve_yeniden_abone_olunca_ayni_satir_aktif_olur(client, db):
    await client.post("/subscribers", json={"email": "ada@example.com"})
    [(token,)] = await db("SELECT unsubscribe_token FROM subscribers")

    assert (await client.post("/subscribers/unsubscribe", json={"token": token})).status_code == 204
    assert await db("SELECT status FROM subscribers") == [("unsubscribed",)]

    assert (await client.post("/subscribers", json={"email": "ada@example.com"})).status_code == 204
    assert await db("SELECT status FROM subscribers") == [("active",)]


async def test_yanlis_belirtecle_cikilamaz(client, db):
    await client.post("/subscribers", json={"email": "ada@example.com"})
    r = await client.post("/subscribers/unsubscribe", json={"token": "x" * 32})
    assert r.status_code == 404 and r.json()["code"] == "unsubscribe_token_invalid"
    assert await db("SELECT status FROM subscribers") == [("active",)]


async def test_gecersiz_eposta_reddedilir(client):
    r = await client.post("/subscribers", json={"email": "ada"})
    assert r.status_code == 422 and r.json()["fields"][0]["field"] == "email"


async def test_saklanamayan_deger_500_degil_422_dir(client):
    r = await client.post("/subscribers/unsubscribe", json={"token": "a\0b" + "x" * 29})
    assert r.status_code == 422 and r.json()["code"] == "validation_error"
