from ..collections.users import User
from ..tenant import TenantRepo


class UsersRepo(TenantRepo):
    """users deposu."""

    collection = "users"

    def find(self, user_id: str) -> User | None:
        return next((r for r in self.rows if r.id == user_id), None)

    def find_by_email(self, email: str) -> User | None:
        return next((r for r in self.rows if r.email == email), None)

    def insert(self, user: User) -> User:
        self.rows.append(user)
        return user
