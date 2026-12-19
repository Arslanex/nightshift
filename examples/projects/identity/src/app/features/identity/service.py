from app.infra.store import Session, SessionsRepo, User, UsersRepo
from app.lib.credentials import hash_password, verify_password

from .errors import IdentityError
from .errors import IdentityErrorCode as Code
from .schema import CredentialsIn, SessionOut, UserOut


class IdentityService:
    def __init__(self, users: UsersRepo, sessions: SessionsRepo) -> None:
        self.users = users
        self.sessions = sessions

    async def register(self, data: CredentialsIn) -> UserOut:
        if await self.users.find_by_email(data.email):
            raise IdentityError(Code.email_taken)
        row = await self.users.insert(User(email=data.email, password_hash=hash_password(data.password)))
        return UserOut(id=row.id, email=row.email)

    async def login(self, data: CredentialsIn) -> SessionOut:
        row = await self.users.find_by_email(data.email)
        if row is None or not verify_password(data.password, row.password_hash):
            raise IdentityError(Code.bad_credentials)
        session = await self.sessions.create(Session(user_id=row.id))
        return SessionOut(token=session.token)

    async def logout(self, token: str) -> None:
        if not await self.sessions.delete(token):
            raise IdentityError(Code.no_session)
