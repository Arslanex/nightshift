import asyncio


async def test_posta_sunucusu_takilsa_da_uygulama_acilir(app, monkeypatch):
    """Bekleyen gönderim açılışı tutarsa kapsayıcı sağlıksız sayılır ve site kapalı kalır."""
    started = asyncio.Event()

    async def stuck(*_):
        started.set()
        await asyncio.sleep(60)

    monkeypatch.setattr("app.features.issues.service.send_pending", stuck)
    async with asyncio.timeout(5):
        async with app.router.lifespan_context(app):
            await started.wait()
