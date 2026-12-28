from typing import Annotated

from fastapi import Depends, Request

from app.core import log
from app.core.actor import Actor
from app.core.errors import Unauthorized
from app.features.auth import service as auth
from app.infra.database.uow import PlatformUnitOfWork, UnitOfWork
from app.ports import PasswordHasher

SESSION_COOKIE = "session"

# Uçların üç düzeyi vardır. İlk ikisi burada adıyla durur; listede olmayan her uç kurum düzeyindedir.
OPEN_ROUTES = frozenset({  # hiçbir şey istemez
    ("POST", "/auth/login"), ("POST", "/auth/register"), ("POST", "/auth/signup"),
    ("POST", "/auth/forgot-password"), ("POST", "/auth/reset-password"),
})
USER_ROUTES = frozenset({  # yalnız oturum ister; kurum seçili olmayabilir
    ("GET", "/auth/session"), ("POST", "/auth/logout"), ("POST", "/auth/password"), ("POST", "/auth/switch-tenant"),
    ("GET", "/tenants"), ("POST", "/tenants"),
    ("GET", "/my-invitations"), ("POST", "/my-invitations/{invitation_id}/accept"),
})


def get_platform_uow(request: Request) -> PlatformUnitOfWork:
    return request.app.state.runtime.platform_uow()


def get_hasher(request: Request) -> PasswordHasher:
    return request.app.state.runtime.hasher


PlatformUow = Annotated[PlatformUnitOfWork, Depends(get_platform_uow)]
Hasher = Annotated[PasswordHasher, Depends(get_hasher)]


async def require_level(request: Request, uow: PlatformUow) -> None:
    """Uygulamanın bütün uçlarında çalışır (main.py). Düzeyini karşılamayan istek servise ulaşmaz."""
    route = (request.method, request.scope["route"].path)
    if route in OPEN_ROUTES:
        return
    token = get_session_token(request)
    if route in USER_ROUTES:
        request.state.user_id = await auth.resolve_user(token, uow)
        log.bind(user_id=request.state.user_id)
    else:
        actor = request.state.actor = await auth.resolve_actor(token, uow)
        log.bind(user_id=actor.user_id, tenant_id=actor.tenant_id)


def get_session_token(request: Request) -> str:
    token = request.cookies.get(SESSION_COOKIE)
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
