import secrets
from datetime import timedelta

from app.core.actor import Actor
from app.core.clock import utcnow
from app.core.errors import AppError, Unauthorized
from app.domain import access
from app.domain.user import Session, User, token_hash
from app.features.auth.schema import ChangePasswordIn, LoginIn, SessionOut
from app.infra.database.uow import UnitOfWork
from app.ports import PasswordHasher


class LoginInvalid(AppError):
    """Adres yok, parola yanlış ve hesap kapalı aynı cevabı verir."""

    code = "login_invalid"
    kind = "unauthorized"
    message = "E-posta veya parola hatalı."


class PasswordWrong(AppError):
    code = "password_wrong"
    kind = "invalid"
    message = "Şu anki parola hatalı."


async def login(data: LoginIn, uow: UnitOfWork, hasher: PasswordHasher, session_hours: int) -> tuple[str, SessionOut]:
    """Oturum belirtecini ve oturum bilgisini döner. Belirteç yalnız burada düz metindir."""
    async with uow:
        attempt = await uow.login_attempts.register(data.email, utcnow())
        user = await uow.users.get_by_email(data.email)
        await uow.commit()
    attempt.ensure_allowed()
    if not await hasher.verify(data.password, user.password_hash if user else None) or user is None:
        raise LoginInvalid()

    token, now = secrets.token_urlsafe(32), utcnow()
    async with uow:
        # Parola hesaplanırken hesap kapatılmış veya parola değişmiş olabilir; satır kilitlenip yeniden bakılır.
        current = await uow.users.get(user.id, for_update=True)
        if current is None or not current.active or current.password_hash != user.password_hash:
            raise LoginInvalid()
        await uow.sessions.delete_expired(now)
        await uow.login_attempts.clear(data.email, now)
        uow.sessions.add(
            Session(token_hash=token_hash(token), user_id=user.id, expires_at=now + timedelta(hours=session_hours))
        )
        await uow.commit()
    return token, _session_out(current)


async def resolve_session(token: str, uow: UnitOfWork) -> Actor:
    async with uow:
        session = await uow.sessions.get_valid(token_hash(token), utcnow())
        user = await uow.users.get(session.user_id) if session else None
    if user is None or not user.active:
        raise Unauthorized()
    return Actor(user_id=user.id, role=user.role)


async def current(actor: Actor, uow: UnitOfWork) -> SessionOut:
    async with uow:
        user = await uow.users.get(actor.user_id)
    if user is None:
        raise Unauthorized()
    return _session_out(user)


async def logout(token: str, uow: UnitOfWork) -> None:
    async with uow:
        await uow.sessions.delete_token(token_hash(token))
        await uow.commit()


async def change_password(
    data: ChangePasswordIn, token: str, actor: Actor, uow: UnitOfWork, hasher: PasswordHasher
) -> None:
    """Kullanıcı kendi parolasını değiştirir; diğer bütün oturumları kapanır."""
    async with uow:
        user = await uow.users.get(actor.user_id)
    if user is None or not await hasher.verify(data.current_password, user.password_hash):
        raise PasswordWrong()
    hashed = await hasher.hash(data.new_password)
    async with uow:
        current_user = await uow.users.get(actor.user_id, for_update=True)
        if current_user is None or current_user.password_hash != user.password_hash:
            raise PasswordWrong()
        current_user.password_hash = hashed
        await uow.sessions.delete_for_user(actor.user_id, keep=token_hash(token))
        await uow.commit()


def _session_out(user: User) -> SessionOut:
    actor = Actor(user_id=user.id, role=user.role)
    return SessionOut(
        user_id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        can_manage_users=access.can_manage_users(actor),
        can_archive_contacts=access.can_archive_contact(actor),
    )
