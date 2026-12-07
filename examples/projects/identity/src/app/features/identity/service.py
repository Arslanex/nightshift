from app.infra.store import SessionsRepo, UsersRepo
from app.lib.passwords import hash_password, verify_password

from .errors import IdentityError
from .errors import IdentityErrorCode as Code
from .schema import SessionOut, UserOut


class IdentityService:
    def __init__(self, users: UsersRepo, sessions: SessionsRepo) -> None:
        self.users = users
        self.sessions = sessions

    async def register(self, email: str, password: str) -> UserOut:
        if await self.users.find_by_email(email):
            raise IdentityError(Code.email_taken)
        row = await self.users.insert(email, hash_password(password))
        return UserOut(id=row["id"], email=email)

    async def login(self, email: str, password: str) -> SessionOut:
        row = await self.users.find_by_email(email)
        if row is None or not verify_password(password, row["password_hash"]):
            raise IdentityError(Code.bad_credentials)
        return SessionOut(token=await self.sessions.create(row["id"]))

    async def logout(self, token: str) -> None:
        if not await self.sessions.delete(token):
            raise IdentityError(Code.no_session)
