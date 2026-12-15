"""API yüzeyi uçtan uca (FastAPI kuruluysa): çekirdek zinciri, hata tablosu, yüzey öneki."""

import unittest

from support import URL, kit


def client():
    try:
        from fastapi.testclient import TestClient
    except ImportError as exc:
        raise unittest.SkipTest("fastapi yok") from exc
    from app.interface import api
    from app.interface.http import build
    return TestClient(build(kit(), [api.surface]))


def test_request_returns_201_and_request_id():
    r = client().post("/v1/downloads", json={"url": URL}, headers={"x-request-id": "abc"})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "queued"
    assert r.headers["x-request-id"] == "abc"


def test_error_code_maps_to_status_and_body():
    c = client()
    r = c.post("/v1/downloads", json={"url": "https://example.com/x"})
    assert (r.status_code, r.json()) == (422, {"error": "invalid_url"})
    r = c.get("/v1/library/yok/link")
    assert (r.status_code, r.json()) == (404, {"error": "media_not_found"})
    assert r.headers["x-request-id"]


def test_library_browse_is_mounted_under_prefix():
    c = client()
    assert c.get("/v1/library").status_code == 200
    assert c.get("/library").status_code == 404
