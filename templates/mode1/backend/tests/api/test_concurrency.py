import asyncio

from app.features.issues import service


async def _draft(client, editor) -> str:
    r = await client.post("/issues", json={"title": "Başlık", "body": "Gövde"}, headers=editor)
    return r.json()["id"]


async def test_ayni_anda_iki_yayindan_yalniz_biri_gecer(client, editor):
    for _ in range(5):
        path = f"/issues/{await _draft(client, editor)}/publish"
        results = await asyncio.gather(client.post(path, headers=editor), client.post(path, headers=editor))
        assert sorted(r.status_code for r in results) == [200, 409]


async def test_ayni_anda_calisan_iki_gonderici_ayni_postayi_atmaz(app, client, editor, mailer, db):
    for i in range(3):
        await client.post("/subscribers", json={"email": f"a{i}@example.com"})
    issue_id = await _draft(client, editor)
    await db("UPDATE issues SET status = 'published', published_at = now() WHERE id = :id", id=issue_id)
    await db("INSERT INTO deliveries (issue_id, subscriber_id, status) SELECT :id, id, 'pending' FROM subscribers", id=issue_id)
    send = mailer.send

    async def slow(*args) -> None:
        await asyncio.sleep(0.05)
        await send(*args)

    mailer.send = slow
    await asyncio.gather(*(service.send_pending(app.state.uow_factory(), mailer, "http://test") for _ in range(2)))
    assert sorted(to for to, _, _ in mailer.sent) == [f"a{i}@example.com" for i in range(3)]
