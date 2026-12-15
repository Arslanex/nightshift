"""
Çekirdek giriş: yüzeyleri (api, webhooks ...) önekleriyle bağlar; yüzeyleri tanımaz, main.py verir.
İş rotası taşımaz; yalnız süreç sağlığı (/health/live, /health/ready) buradadır.
"""

import asyncio
from dataclasses import dataclass, field

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse

from app.bootstrap import Container

from . import errors
from .middleware import request_id

# Her HTTP isteğinde, dıştan içe bu sırayla (ör. request_id, logging, limits). Yüzeyin kendi zinciri bundan sonra koşar.
MIDDLEWARE = [request_id]
READY_TIMEOUT = 2.0   # saniye: hazırlık denetiminin üst süresi (sonda beklemez)


@dataclass
class Surface:
    name: str
    prefix: str
    routers: list[APIRouter]
    middleware: list = field(default_factory=list)


def _apply(app: FastAPI, chain: list) -> None:
    for mw in reversed(chain):  # Starlette: son eklenen en dışta
        app.add_middleware(mw.Middleware)


def build(container: Container, surfaces: list[Surface]) -> FastAPI:
    root = FastAPI()
    root.state.container = container
    errors.install(root)

    @root.get("/health/live", include_in_schema=False)
    async def live() -> dict:   # süreç ayakta mı: bağımlılık denetlemez (yeniden başlatma kararı buna bakar)
        return {"ok": True}

    @root.get("/health/ready", include_in_schema=False)
    async def ready() -> JSONResponse:   # trafik alabilir mi: Container.ready() bağlantıları dener
        try:   # asılı ya da hata veren denetim 503'tür (500 değil), sonda bekletmez
            checks = await asyncio.wait_for(container.ready(), timeout=READY_TIMEOUT)
        except Exception:   # noqa: BLE001 — hangi hata olursa olsun hazır değil
            checks = {"ready": False}
        ok = all(up for name, up in checks.items() if name not in container.OPTIONAL)   # isteğe bağlı olan raporlanır, durdurmaz
        return JSONResponse({"ok": ok, "checks": checks}, status_code=200 if ok else 503)

    _apply(root, MIDDLEWARE)
    for s in surfaces:
        sub = FastAPI(title=s.name)
        sub.state.container = container
        errors.install(sub)
        _apply(sub, s.middleware)
        for router in s.routers:
            sub.include_router(router)
        root.mount(s.prefix, sub)
    return root
