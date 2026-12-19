from ..collections.sessions import Session
from ..tenant import TenantRepo


class SessionsRepo(TenantRepo):
    """sessions deposu: jeton özetiyle arar."""

    collection = "sessions"

    def find_by_hash(self, token_hash: str) -> Session | None:
        return next((r for r in self.rows if r.token_hash == token_hash), None)

    def insert(self, session: Session) -> Session:
        self.rows.append(session)
        return session

    def delete_by_hash(self, token_hash: str) -> bool:
        before = len(self.rows)
        self.rows[:] = [r for r in self.rows if r.token_hash != token_hash]
        return len(self.rows) < before
