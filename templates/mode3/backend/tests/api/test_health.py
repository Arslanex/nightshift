async def test_saglik_ucu_veritabanina_ulasir(client):
    r = await client.get("/health")
    assert (r.status_code, r.json()) == (200, {"status": "ok"})


async def test_saglik_ucu_veritabani_yoksa_hata_doner(app, monkeypatch):
    import httpx
    from app.infra.database.uow import PlatformUnitOfWork

    async def down(_):
        raise OSError("veritabanı yok")

    monkeypatch.setattr(PlatformUnitOfWork, "ping", down)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as c:
        r = await c.get("/health")
    assert (r.status_code, r.json()["code"]) == (500, "internal_error")
