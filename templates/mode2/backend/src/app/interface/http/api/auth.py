from fastapi import APIRouter, Request, Response

from app.features.auth import service
from app.features.auth.schema import ChangePasswordIn, ForgotPasswordIn, LoginIn, ResetByLinkIn, SessionOut
from app.interface.http.deps import CurrentActor, Hasher, SessionToken, Uow, session_cookie

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=SessionOut)
async def login(data: LoginIn, request: Request, response: Response, uow: Uow, hasher: Hasher) -> SessionOut:
    settings = request.app.state.runtime.settings
    token, session = await service.login(data, request.cookies.get(session_cookie(request)), uow, hasher, settings.session_hours)
    # Strict: çerez başka siteden gelen hiçbir isteğe eklenmez; ayrı CSRF belirteci gerekmez.
    response.set_cookie(
        session_cookie(request), token, max_age=settings.session_hours * 3600,
        httponly=True, secure=settings.cookie_secure, samesite="strict",
    )
    return session


@router.get("/session", response_model=SessionOut)
async def current(actor: CurrentActor, uow: Uow) -> SessionOut:
    return await service.current(actor, uow)


@router.post("/logout", status_code=204)
async def logout(token: SessionToken, request: Request, response: Response, uow: Uow) -> None:
    await service.logout(token, uow)
    _delete_cookie(request, response)


@router.post("/password", status_code=204)
async def change_password(
    data: ChangePasswordIn, token: SessionToken, actor: CurrentActor, uow: Uow, hasher: Hasher
) -> None:
    await service.change_password(data, token, actor, uow, hasher)


@router.post("/forgot-password", status_code=204)
async def forgot_password(data: ForgotPasswordIn, uow: Uow) -> None:
    await service.forgot_password(data, uow)


@router.post("/reset-password", status_code=204)
async def reset_by_link(data: ResetByLinkIn, request: Request, response: Response, uow: Uow, hasher: Hasher) -> None:
    await service.reset_by_link(data, request.cookies.get(session_cookie(request)), uow, hasher)
    _delete_cookie(request, response)


def _delete_cookie(request: Request, response: Response) -> None:
    secure = request.app.state.runtime.settings.cookie_secure
    response.delete_cookie(session_cookie(request), secure=secure, httponly=True, samesite="strict")
