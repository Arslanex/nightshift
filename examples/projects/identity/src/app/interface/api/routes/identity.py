from fastapi import APIRouter, Depends

from app.bootstrap import Container
from app.features.identity import CredentialsIn
from app.interface.http.deps import container

router = APIRouter(prefix="/auth")


@router.post("/register", operation_id="register")
async def register(data: CredentialsIn, c: Container = Depends(container)):
    return await c.identity.register(data)


@router.post("/login", operation_id="login")
async def login(data: CredentialsIn, c: Container = Depends(container)):
    return await c.identity.login(data)


@router.post("/logout", operation_id="logout")
async def logout(token: str, c: Container = Depends(container)):
    await c.identity.logout(token)
