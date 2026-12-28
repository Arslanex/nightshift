"""Yeni eklenen her uç kendiliğinden kapalıdır. Bu dosya korunur: gece ajanı değiştiremez."""

from app.interface.http.deps import OPEN_ROUTES


async def test_acik_uc_listesi_disindaki_her_uc_oturumsuz_401_doner(app, client):
    routes = {(m.upper(), p) for p, item in app.openapi()["paths"].items() for m in item}
    # Açık uç eklemek bilinçli karardır.
    posts = {("POST", f"/auth/{name}") for name in ("login", "forgot-password", "reset-password")}
    assert OPEN_ROUTES == posts | {("GET", "/health")}  # /health şemada görünmez
    assert posts < routes
    for method, path in sorted(routes - OPEN_ROUTES):
        for cookies in ({}, {"Cookie": "__Host-session=yanlis"}):
            r = await client.request(method, path.replace("{", "").replace("}", ""), json={}, headers=cookies)
            assert (r.status_code, r.json()["code"]) == (401, "session_invalid"), (method, path)


async def test_sema_ve_belge_adresleri_kapalidir(client):
    for path in ("/openapi.json", "/docs", "/redoc"):
        assert (await client.get(path)).status_code == 404
