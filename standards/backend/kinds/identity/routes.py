from fastapi import APIRouter, Depends, Request

from app.bootstrap import Container
from app.features.identity import CredentialsIn
from app.interface.http.deps import container
from app.interface.http.security.bearer import bearer

router = APIRouter(prefix="/auth")


# auth: public
@router.post("/register", operation_id="register")
def register(data: CredentialsIn, c: Container = Depends(container)):
    return c.identity.register(data)


# auth: public
@router.post("/login", operation_id="login")
def login(data: CredentialsIn, c: Container = Depends(container)):
    return c.identity.login(data)


@router.post("/logout", operation_id="logout")
def logout(request: Request, c: Container = Depends(container)):
    token = bearer(request.headers.get("authorization")) or ""
    c.identity.logout(token)
    return {"ok": True}


@router.get("/me", operation_id="me")
def me(request: Request, c: Container = Depends(container)):
    token = bearer(request.headers.get("authorization")) or ""
    return c.identity.authenticate(token)
