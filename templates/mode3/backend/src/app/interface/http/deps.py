from typing import Annotated

from fastapi import Depends, Request

from app.core import log
from app.core.actor import Actor
from app.core.errors import SessionChanged, Unauthorized
from app.features.auth import service as auth
from app.infra.database.uow import PlatformUnitOfWork, UnitOfWork
from app.ports import PasswordHasher


def session_cookie(request: Request) -> str:
    """`__Host-`: tarayıcı çerezi yalnız HTTPS'te ve yalnız bu adres için kabul eder; alt alan adı üstüne yazamaz."""
    return "__Host-session" if request.app.state.runtime.settings.cookie_secure else "session"


# Uçların üç düzeyi vardır. İlk ikisi burada adıyla durur; listede olmayan her uç kurum düzeyindedir.
OPEN_ROUTES = frozenset({  # hiçbir şey istemez
    ("GET", "/health"),
    ("POST", "/auth/login"), ("POST", "/auth/register"), ("POST", "/auth/signup"),
    ("POST", "/auth/forgot-password"), ("POST", "/auth/reset-password"),
})
USER_ROUTES = frozenset({  # yalnız oturum ister; kurum seçili olmayabilir
    ("GET", "/auth/session"), ("POST", "/auth/logout"), ("POST", "/auth/password"), ("POST", "/auth/switch-tenant"),
    ("GET", "/tenants"), ("POST", "/tenants"),
    ("GET", "/my-invitations"), ("POST", "/my-invitations/{invitation_id}/accept"),
})


# Ekran eski olsa da çalışır: biri ekranı yeniler, öbürü oturumu kapatır.
ANY_SESSION = frozenset({("GET", "/auth/session"), ("POST", "/auth/logout")})


def get_platform_uow(request: Request) -> PlatformUnitOfWork:
    return request.app.state.runtime.platform_uow()


def get_hasher(request: Request) -> PasswordHasher:
    return request.app.state.runtime.hasher


PlatformUow = Annotated[PlatformUnitOfWork, Depends(get_platform_uow)]
Hasher = Annotated[PasswordHasher, Depends(get_hasher)]


def ensure_same_session(request: Request, user_id: str, tenant_id: str | None = None) -> None:
    """İstemci ekranda kimi ve hangi kurumu gösterdiğini söyler; oturum başka pencerede değiştiyse istek yanlış yere yazılmaz.

    Yetki ve kapsam bu başlıktan okunmaz; yalnız oturumla karşılaştırılır. Kurum düzeyinde olmayan uçta yalnız kişiye bakılır.
    """
    shown = request.headers.get("X-Acting-As")
    if not shown:
        return
    if shown.split(":")[0] != user_id or (tenant_id and shown != f"{user_id}:{tenant_id}"):
        raise SessionChanged()


async def require_level(request: Request, uow: PlatformUow) -> None:
    """Uygulamanın bütün uçlarında çalışır (main.py). Düzeyini karşılamayan istek servise ulaşmaz."""
    route = (request.method, request.scope["route"].path)
    if route in OPEN_ROUTES:
        return
    token = get_session_token(request)
    if route in USER_ROUTES:
        request.state.user_id = await auth.resolve_user(token, uow)
        log.bind(user_id=request.state.user_id)
        if route not in ANY_SESSION:
            ensure_same_session(request, request.state.user_id)
    else:
        actor = request.state.actor = await auth.resolve_actor(token, uow)
        log.bind(user_id=actor.user_id, tenant_id=actor.tenant_id)
        ensure_same_session(request, actor.user_id, actor.tenant_id)


def get_session_token(request: Request) -> str:
    token = request.cookies.get(session_cookie(request))
    if not token:
        raise Unauthorized()
    return token


def get_actor(request: Request) -> Actor:
    return request.state.actor


def get_user_id(request: Request) -> str:
    return request.state.user_id


CurrentActor = Annotated[Actor, Depends(get_actor)]
CurrentUser = Annotated[str, Depends(get_user_id)]
SessionToken = Annotated[str, Depends(get_session_token)]


def get_uow(request: Request, actor: CurrentActor) -> UnitOfWork:
    """Kapsam her zaman isteği yapanın kurumudur; yoldan, gövdeden veya başlıktan alınmaz."""
    return request.app.state.runtime.uow_for(actor.tenant_id)


Uow = Annotated[UnitOfWork, Depends(get_uow)]
