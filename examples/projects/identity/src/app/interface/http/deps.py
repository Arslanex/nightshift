"""İşleyicilere süreç ömürlü container'ı verir (FastAPI Depends). Uca özel koşullar (rol, kota) da burada bağımlılıktır."""

from fastapi import Request

from app.bootstrap import Container


def container(request: Request) -> Container:
    return request.app.state.container
