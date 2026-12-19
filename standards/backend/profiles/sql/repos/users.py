from sqlalchemy import select

from ..models.users import User


class UsersRepo:
    """users deposu: model alır, model döner."""

    def __init__(self, session) -> None:
        self._session = session

    def find(self, user_id: str) -> User | None:
        return self._session.get(User, user_id)

    def find_by_email(self, email: str) -> User | None:
        return self._session.scalar(select(User).where(User.email == email))

    def insert(self, user: User) -> User:
        self._session.add(user)
        self._session.flush()
        return user
