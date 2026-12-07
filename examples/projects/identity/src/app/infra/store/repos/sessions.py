import secrets

from ..tenant import TenantRepo


class SessionsRepo(TenantRepo):
    collection = "sessions"

    async def create(self, user_id: str) -> str:
        token = secrets.token_hex(16)
        self.rows.append({"token": token, "user_id": user_id})
        return token

    async def delete(self, token: str) -> bool:
        before = len(self.rows)
        self.rows[:] = [r for r in self.rows if r["token"] != token]
        return len(self.rows) < before
