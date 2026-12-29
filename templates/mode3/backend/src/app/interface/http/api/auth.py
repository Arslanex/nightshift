from fastapi import APIRouter, Request, Response

from app.domain.email_link import LinkPurpose
from app.features.auth import service
from app.features.auth.schema import (
    ChangePasswordIn,
    CompleteSignupIn,
    EmailIn,
    LoginIn,
    ResetByLinkIn,
    SessionOut,
    SwitchTenantIn,
)
from app.interface.http.deps import CurrentUser, Hasher, PlatformUow, SessionToken, session_cookie

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookie(request: Request, response: Response, token: str) -> None:
    settings = request.app.state.runtime.settings
    # Strict: çerez başka siteden gelen hiçbir isteğe eklenmez; ayrı CSRF belirteci gerekmez.
    response.set_cookie(
        session_cookie(request), token, max_age=settings.session_hours * 3600,
        httponly=True, secure=settings.cookie_secure, samesite="strict",
    )


@router.post("/register", status_code=204)
async def register(data: EmailIn, uow: PlatformUow) -> None:
    await service.request_link(data, LinkPurpose.SIGNUP, uow)


@router.post("/signup", response_model=SessionOut, status_code=201)
async def complete_signup(
    data: CompleteSignupIn, request: Request, response: Response, uow: PlatformUow, hasher: Hasher
) -> SessionOut:
    old, hours = request.cookies.get(session_cookie(request)), request.app.state.runtime.settings.session_hours
    token, session = await service.complete_signup(data, old, uow, hasher, hours)
    _set_cookie(request, response, token)
    return session


@router.post("/login", response_model=SessionOut)
async def login(data: LoginIn, request: Request, response: Response, uow: PlatformUow, hasher: Hasher) -> SessionOut:
    old, hours = request.cookies.get(session_cookie(request)), request.app.state.runtime.settings.session_hours
    token, session = await service.login(data, old, uow, hasher, hours)
    _set_cookie(request, response, token)
    return session


@router.get("/session", response_model=SessionOut)
async def current(token: SessionToken, uow: PlatformUow) -> SessionOut:
    return await service.current(token, uow)


@router.post("/switch-tenant", response_model=SessionOut)
async def switch_tenant(data: SwitchTenantIn, token: SessionToken, uow: PlatformUow) -> SessionOut:
    return await service.switch_tenant(data, token, uow)


@router.post("/logout", status_code=204)
async def logout(token: SessionToken, request: Request, response: Response, uow: PlatformUow) -> None:
    await service.logout(token, uow)
    _delete_cookie(request, response)


@router.post("/password", status_code=204)
async def change_password(
    data: ChangePasswordIn, token: SessionToken, user_id: CurrentUser, uow: PlatformUow, hasher: Hasher
) -> None:
    await service.change_password(data, token, user_id, uow, hasher)


@router.post("/forgot-password", status_code=204)
async def forgot_password(data: EmailIn, uow: PlatformUow) -> None:
    await service.request_link(data, LinkPurpose.PASSWORD, uow)


@router.post("/reset-password", status_code=204)
async def reset_by_link(data: ResetByLinkIn, request: Request, response: Response, uow: PlatformUow, hasher: Hasher) -> None:
    await service.reset_by_link(data, request.cookies.get(session_cookie(request)), uow, hasher)
    _delete_cookie(request, response)


def _delete_cookie(request: Request, response: Response) -> None:
    secure = request.app.state.runtime.settings.cookie_secure
    response.delete_cookie(session_cookie(request), secure=secure, httponly=True, samesite="strict")
