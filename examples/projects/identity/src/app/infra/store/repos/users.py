from ..collections.users import User
from ..tenant import TenantRepo


class UsersRepo(TenantRepo):
    collection = "users"

    async def find_by_email(self, email: str) -> User | None:
        return next((r for r in self.rows if r.email == email), None)

    async def insert(self, user: User) -> User:
        user.id = f"u{len(self.rows) + 1}"
        self.rows.append(user)
        return user
