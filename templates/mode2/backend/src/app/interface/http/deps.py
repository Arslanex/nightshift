from typing import Annotated

from fastapi import Depends, Request

from app.core.actor import Actor
from app.core.errors import Unauthorized
from app.features.auth import service as auth
from app.infra.database.uow import UnitOfWork
from app.ports import PasswordHasher

SESSION_COOKIE = "session"

# Oturumsuz çağrılabilen uçların tam listesi. Burada olmayan her uç kapalıdır.
OPEN_ROUTES = frozenset({
    ("POST", "/auth/login"), ("POST", "/auth/forgot-password"), ("POST", "/auth/reset-password"),
})


def get_uow(request: Request) -> UnitOfWork:
    return request.app.state.runtime.uow_factory()


def get_hasher(request: Request) -> PasswordHasher:
    return request.app.state.runtime.hasher


Uow = Annotated[UnitOfWork, Depends(get_uow)]
Hasher = Annotated[PasswordHasher, Depends(get_hasher)]


async def require_session(request: Request, uow: Uow) -> None:
    """Uygulamanın bütün uçlarında çalışır (main.py). Oturumu yoksa istek servise ulaşmaz."""
    if (request.method, request.scope["route"].path) not in OPEN_ROUTES:
        request.state.actor = await auth.resolve_session(get_session_token(request), uow)


def get_session_token(request: Request) -> str:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise Unauthorized()
    return token


def get_actor(request: Request) -> Actor:
    return request.state.actor


CurrentActor = Annotated[Actor, Depends(get_actor)]
SessionToken = Annotated[str, Depends(get_session_token)]
