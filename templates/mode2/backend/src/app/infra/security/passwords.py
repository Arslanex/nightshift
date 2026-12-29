import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import argon2
from argon2.exceptions import InvalidHashError, VerificationError

from app.ports import PasswordHasher


class Argon2PasswordHasher(PasswordHasher):
    """Argon2id. Hesap bilerek pahalıdır; olay döngüsünü tutmamak için ayrı iş parçacığında çalışır."""

    def __init__(self, **cost: int) -> None:
        self._argon2 = argon2.PasswordHasher(**cost)
        # Her hesap 64 MB bellek tutar; sınır olmazsa giriş yağmuru sunucunun belleğini bitirir.
        self._threads = ThreadPoolExecutor(max_workers=4, thread_name_prefix="argon2")
        self._decoy = self._argon2.hash("bu parola hiçbir kullanıcının değil")

    async def _run[T](self, work: Callable[..., T], *args: str) -> T:
        return await asyncio.get_running_loop().run_in_executor(self._threads, work, *args)

    async def hash(self, password: str) -> str:
        return await self._run(self._argon2.hash, password)

    async def verify(self, password: str, hashed: str | None) -> bool:
        matches = await self._run(self._verify, password, hashed or self._decoy)
        return matches and hashed is not None

    def _verify(self, password: str, hashed: str) -> bool:
        try:
            return self._argon2.verify(hashed, password)
        except (VerificationError, InvalidHashError):
            return False
