import secrets
from typing import Annotated

from fastapi import Depends, Header, Request

from app.core.errors import AppError
from app.infra.database.uow import UnitOfWork
from app.ports import Mailer


class EditorTokenInvalid(AppError):
    code = "editor_token_invalid"
    kind = "unauthorized"
    message = "Editör belirteci eksik veya hatalı."


def get_uow(request: Request) -> UnitOfWork:
    return request.app.state.uow_factory()


def get_mailer(request: Request) -> Mailer:
    return request.app.state.mailer


def get_site_url(request: Request) -> str:
    return request.app.state.site_url


def require_editor(request: Request, authorization: Annotated[str, Header()] = "") -> None:
    """Editör uçları `Authorization: Bearer <APP_EDITOR_TOKEN>` başlığıyla korunur."""
    scheme, _, token = authorization.partition(" ")
    expected = request.app.state.editor_token
    if scheme.lower() != "bearer" or not secrets.compare_digest(token.encode(), expected.encode()):
        raise EditorTokenInvalid()


Uow = Annotated[UnitOfWork, Depends(get_uow)]
