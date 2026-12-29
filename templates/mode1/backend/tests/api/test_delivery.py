from app.features.issues import service


async def _publish(client, editor):
    draft = (await client.post("/issues", json={"title": "Sayı 1", "body": "Gövde"}, headers=editor)).json()
    await client.post(f"/issues/{draft['id']}/publish", headers=editor)
    return draft["id"]


async def test_yayin_yalniz_aktif_abonelere_gider(client, editor, mailer, db):
    for email in ("ada@example.com", "bob@example.com"):
        await client.post("/subscribers", json={"email": email})
    [(token,)] = await db("SELECT unsubscribe_token FROM subscribers WHERE email = 'bob@example.com'")
    await client.post("/subscribers/unsubscribe", json={"token": token})

    await _publish(client, editor)

    assert [(to, subject) for to, subject, _ in mailer.sent] == [("ada@example.com", "Sayı 1")]
    assert "/unsubscribe?token=" in mailer.sent[0][2]
    assert await db("SELECT status FROM deliveries") == [("sent",)]


async def test_send_pending_ikinci_kez_calisinca_tekrar_gondermez(app, client, editor, mailer):
    await client.post("/subscribers", json={"email": "ada@example.com"})
    await _publish(client, editor)
    assert len(mailer.sent) == 1

    again = await service.send_pending(app.state.uow_factory(), mailer, "http://test")
    assert again == 0 and len(mailer.sent) == 1


async def test_gonderim_basarisizsa_satir_pending_kalir_ve_sonra_gonderilir(app, client, editor, mailer, db):
    await client.post("/subscribers", json={"email": "ada@example.com"})

    async def fail(*_):
        raise ConnectionError("smtp kapalı")

    ok, mailer.send = mailer.send, fail
    await _publish(client, editor)
    assert await db("SELECT status FROM deliveries") == [("pending",)]

    mailer.send = ok
    assert await service.send_pending(app.state.uow_factory(), mailer, "http://test") == 1
    assert await db("SELECT status FROM deliveries") == [("sent",)]


async def test_bekleyen_gonderim_cikan_aboneye_gitmez(app, client, editor, mailer, db):
    await client.post("/subscribers", json={"email": "ada@example.com"})

    async def fail(*_):
        raise ConnectionError("smtp kapalı")

    ok, mailer.send = mailer.send, fail
    await _publish(client, editor)
    mailer.send = ok

    [(token,)] = await db("SELECT unsubscribe_token FROM subscribers")
    await client.post("/subscribers/unsubscribe", json={"token": token})
    assert await service.send_pending(app.state.uow_factory(), mailer, "http://test") == 0
    assert mailer.sent == []
