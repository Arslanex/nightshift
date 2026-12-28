import asyncio

import argon2
from argon2.exceptions import InvalidHashError, VerificationError

from app.ports import PasswordHasher


class Argon2PasswordHasher(PasswordHasher):
    """Argon2id. Hesap bilerek pahalıdır; olay döngüsünü tutmamak için ayrı iş parçacığında çalışır."""

    def __init__(self, **cost: int) -> None:
        self._argon2 = argon2.PasswordHasher(**cost)
        self._decoy = self._argon2.hash("bu parola hiçbir kullanıcının değil")

    async def hash(self, password: str) -> str:
        return await asyncio.to_thread(self._argon2.hash, password)

    async def verify(self, password: str, hashed: str | None) -> bool:
        matches = await asyncio.to_thread(self._verify, password, hashed or self._decoy)
        return matches and hashed is not None

    def _verify(self, password: str, hashed: str) -> bool:
        try:
            return self._argon2.verify(hashed, password)
        except (VerificationError, InvalidHashError):
            return False
