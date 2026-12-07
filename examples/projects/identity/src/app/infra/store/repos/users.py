from ..tenant import TenantRepo


class UsersRepo(TenantRepo):
    collection = "users"

    async def find_by_email(self, email: str) -> dict | None:
        return next((r for r in self.rows if r["email"] == email), None)

    async def insert(self, email: str, password_hash: str) -> dict:
        row = {"id": f"u{len(self.rows) + 1}", "email": email, "password_hash": password_hash}
        self.rows.append(row)
        return row
