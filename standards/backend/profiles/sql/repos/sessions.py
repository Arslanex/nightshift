from datetime import timezone

from sqlalchemy import delete, select

from ..models.sessions import Session


class SessionsRepo:
    """sessions deposu: jeton özetiyle arar."""

    def __init__(self, session) -> None:
        self._session = session

    def find_by_hash(self, token_hash: str) -> Session | None:
        row = self._session.scalar(select(Session).where(Session.token_hash == token_hash))
        if row is not None and row.expires_at.tzinfo is None:
            row.expires_at = row.expires_at.replace(tzinfo=timezone.utc)   # SQLite farksız datetime döner
        return row

    def insert(self, session: Session) -> Session:
        self._session.add(session)
        self._session.flush()
        return session

    def delete_by_hash(self, token_hash: str) -> bool:
        result = self._session.execute(delete(Session).where(Session.token_hash == token_hash))
        return bool(result.rowcount)
