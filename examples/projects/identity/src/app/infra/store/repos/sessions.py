import secrets

from ..collections.sessions import Session
from ..tenant import TenantRepo


class SessionsRepo(TenantRepo):
    collection = "sessions"

    async def create(self, session: Session) -> Session:
        session.token = secrets.token_hex(16)
        self.rows.append(session)
        return session

    async def delete(self, token: str) -> bool:
        before = len(self.rows)
        self.rows[:] = [r for r in self.rows if r.token != token]
        return len(self.rows) < before
