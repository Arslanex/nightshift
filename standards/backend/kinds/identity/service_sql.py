import secrets
from datetime import timedelta

from app.core.clock import Clock
from app.core.ids import new_id
from app.infra.database import UnitOfWork
from app.infra.database.models.sessions import Session
from app.infra.database.models.users import User
from app.lib.credentials import digest_token, hash_password, verify_password

from .errors import IdentityError
from .errors import IdentityErrorCode as Code
from .schema import ActorOut, CredentialsIn, SessionOut, UserOut

SESSION_TTL = timedelta(days=14)


class IdentityService:
    """Kayıt, giriş, çıkış ve jeton doğrulama. Parola özeti transaction dışında; yazma UnitOfWork içinde."""

    def __init__(self, factory, clock: Clock) -> None:
        self._factory = factory
        self._clock = clock

    def register(self, data: CredentialsIn) -> UserOut:
        digest = hash_password(data.password)
        with UnitOfWork(self._factory) as uow:
            if uow.users.find_by_email(data.email):
                raise IdentityError(Code.email_taken)
            row = uow.users.insert(User(id=new_id(), email=data.email, password_hash=digest))
            uow.commit()
        return UserOut(id=row.id, email=row.email)

    def login(self, data: CredentialsIn) -> SessionOut:
        with UnitOfWork(self._factory, read_only=True) as uow:
            row = uow.users.find_by_email(data.email)
        if row is None or not verify_password(data.password, row.password_hash):
            raise IdentityError(Code.bad_credentials)
        token = secrets.token_urlsafe(32)
        token_hash = digest_token(token)
        expires = self._clock.now() + SESSION_TTL
        with UnitOfWork(self._factory) as uow:
            uow.sessions.insert(Session(id=new_id(), user_id=row.id, token_hash=token_hash, expires_at=expires))
            uow.commit()
        return SessionOut(token=token)

    def logout(self, token: str) -> None:
        token_hash = digest_token(token)
        with UnitOfWork(self._factory) as uow:
            if not uow.sessions.delete_by_hash(token_hash):
                raise IdentityError(Code.no_session)
            uow.commit()

    def authenticate(self, token: str) -> ActorOut:
        if not token:
            raise IdentityError(Code.unauthenticated)
        token_hash = digest_token(token)
        now = self._clock.now()
        with UnitOfWork(self._factory, read_only=True) as uow:
            session = uow.sessions.find_by_hash(token_hash)
            if session is None or session.expires_at <= now:
                raise IdentityError(Code.unauthenticated)
            user = uow.users.find(session.user_id)
        if user is None:
            raise IdentityError(Code.unauthenticated)
        return ActorOut(id=user.id, tenant_id=user.tenant_id, roles=["member"])
