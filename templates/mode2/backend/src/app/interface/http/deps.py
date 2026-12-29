from typing import Annotated

from fastapi import Depends, Request

from app.core import log
from app.core.actor import Actor
from app.core.errors import SessionChanged, Unauthorized
from app.features.auth import service as auth
from app.infra.database.uow import UnitOfWork
from app.ports import PasswordHasher


def session_cookie(request: Request) -> str:
    """`__Host-`: tarayıcı çerezi yalnız HTTPS'te ve yalnız bu adres için kabul eder; alt alan adı üstüne yazamaz."""
    return "__Host-session" if request.app.state.runtime.settings.cookie_secure else "session"


# Oturumsuz çağrılabilen uçların tam listesi. Burada olmayan her uç kapalıdır.
OPEN_ROUTES = frozenset({
    ("GET", "/health"),
    ("POST", "/auth/login"), ("POST", "/auth/forgot-password"), ("POST", "/auth/reset-password"),
})


# Ekran eski olsa da çalışır: biri ekranı yeniler, öbürü oturumu kapatır.
ANY_SESSION = frozenset({("GET", "/auth/session"), ("POST", "/auth/logout")})


def get_uow(request: Request) -> UnitOfWork:
    return request.app.state.runtime.uow_factory()


def get_hasher(request: Request) -> PasswordHasher:
    return request.app.state.runtime.hasher


Uow = Annotated[UnitOfWork, Depends(get_uow)]
Hasher = Annotated[PasswordHasher, Depends(get_hasher)]


def ensure_same_session(request: Request, now: str) -> None:
    """İstemci ekranda kimi gösterdiğini söyler; oturum başka pencerede değiştiyse istek yanlış yere yazılmaz.

    Yetki ve kapsam bu başlıktan okunmaz; yalnız oturumla karşılaştırılır.
    """
    shown = request.headers.get("X-Acting-As")
    if shown and shown != now:
        raise SessionChanged()


async def require_session(request: Request, uow: Uow) -> None:
    """Uygulamanın bütün uçlarında çalışır (main.py). Oturumu yoksa istek servise ulaşmaz."""
    route = (request.method, request.scope["route"].path)
    if route in OPEN_ROUTES:
        return
    actor = request.state.actor = await auth.resolve_session(get_session_token(request), uow)
    log.bind(user_id=actor.user_id)
    if route not in ANY_SESSION:
        ensure_same_session(request, actor.user_id)


def get_session_token(request: Request) -> str:
    token = request.cookies.get(session_cookie(request))
    if not token:
        raise Unauthorized()
    return token


def get_actor(request: Request) -> Actor:
    return request.state.actor


CurrentActor = Annotated[Actor, Depends(get_actor)]
SessionToken = Annotated[str, Depends(get_session_token)]
