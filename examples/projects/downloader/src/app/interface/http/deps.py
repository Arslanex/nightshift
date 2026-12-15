"""İşleyicilere süreç ömürlü container'ı verir (FastAPI Depends)."""

from fastapi import Request

from app.bootstrap import Container


def container(request: Request) -> Container:
    return request.app.state.container
