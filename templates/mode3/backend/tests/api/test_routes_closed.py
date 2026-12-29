"""Yeni eklenen her uç kendiliğinden kurum düzeyindedir. Bu dosya korunur: gece ajanı değiştiremez."""

import pytest

from app.interface.http.deps import OPEN_ROUTES, USER_ROUTES


@pytest.fixture
def routes(app):
    return {(m.upper(), p) for p, item in app.openapi()["paths"].items() for m in item}


def _url(path: str) -> str:
    return path.replace("{", "").replace("}", "")


def test_acik_ve_kullanici_duzeyi_listeleri_sabittir(routes):
    # Listeye uç eklemek bilinçli karardır.
    assert OPEN_ROUTES == {
        ("POST", f"/auth/{name}") for name in ("login", "register", "signup", "forgot-password", "reset-password")
    } | {("GET", "/health")}  # /health şemada görünmez
    assert USER_ROUTES == {
        ("GET", "/auth/session"), ("POST", "/auth/logout"), ("POST", "/auth/password"), ("POST", "/auth/switch-tenant"),
        ("GET", "/tenants"), ("POST", "/tenants"),
        ("GET", "/my-invitations"), ("POST", "/my-invitations/{invitation_id}/accept"),
    }
    assert (OPEN_ROUTES | USER_ROUTES) - {("GET", "/health")} < routes


async def test_acik_olmayan_her_uc_oturumsuz_401_doner(routes, client):
    for method, path in sorted(routes - OPEN_ROUTES):
        for cookies in ({}, {"Cookie": "__Host-session=yanlis"}):
            r = await client.request(method, _url(path), json={}, headers=cookies)
            assert (r.status_code, r.json()["code"]) == (401, "session_invalid"), (method, path)


async def test_kurum_duzeyindeki_her_uc_kurumsuz_ve_askida_403_doner(routes, sign_in, db):
    nobody, member = await sign_in(None, "yeni@example.com"), await sign_in("admin")
    await db("UPDATE tenants SET status = 'suspended'")
    for method, path in sorted(routes - OPEN_ROUTES - USER_ROUTES):
        for c, code in ((nobody, "tenant_not_selected"), (member, "tenant_suspended")):
            r = await c.request(method, _url(path), json={})
            assert (r.status_code, r.json()["code"]) == (403, code), (method, path)


async def test_sema_ve_belge_adresleri_kapalidir(client):
    for path in ("/openapi.json", "/docs", "/redoc"):
        assert (await client.get(path)).status_code == 404
