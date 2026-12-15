"""Çekirdek giriş: yüzeyleri (api, webhooks ...) önekleriyle bağlar. Rota taşımaz; yüzeyleri tanımaz, main.py verir."""

from dataclasses import dataclass, field

from fastapi import APIRouter, FastAPI

from app.bootstrap import Container

from . import errors
from .middleware import request_id

# Her HTTP isteğinde, dıştan içe bu sırayla (ör. request_id, logging, limits). Yüzeyin kendi zinciri bundan sonra koşar.
MIDDLEWARE = [request_id]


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
