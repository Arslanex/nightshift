import secrets
from datetime import timedelta

from app.core.actor import Actor
from app.core.clock import utcnow
from app.core.errors import AppError, Forbidden, Unauthorized
from app.core.ids import new_id
from app.domain import access
from app.domain.job import Job, JobKind
from app.domain.password_reset import VALID_FOR, ResetLinkInvalid
from app.domain.user import Session, User, token_hash
from app.features.auth.schema import ChangePasswordIn, ForgotPasswordIn, LoginIn, ResetByLinkIn, SessionOut
from app.infra.database.uow import UnitOfWork
from app.ports import Mailer, PasswordHasher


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
        await uow.login_attempts.clear(data.email)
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
        await uow.password_resets.delete_for(current_user.email)
        await uow.commit()


async def forgot_password(data: ForgotPasswordIn, uow: UnitOfWork) -> None:
    """Adres kayıtlı olsun olmasın aynı işi yapar ve aynı cevabı verir; kim olduğuna worker bakar."""
    now, reset_id = utcnow(), new_id()
    async with uow:
        if await uow.password_resets.request(data.email, reset_id, now):
            uow.jobs.add(Job(id=new_id(), kind=JobKind.PASSWORD_LINK, payload={"reset_id": reset_id}, run_at=now))
        await uow.commit()


async def send_password_link(reset_id: str, actor: Actor, uow: UnitOfWork, mailer: Mailer, site_url: str) -> None:
    """Tekrar çalışabilir: gönderilmiş bağlantı ikinci kez gönderilmez."""
    if not access.can_run_system_jobs(actor):
        raise Forbidden()
    token = secrets.token_urlsafe(32)
    async with uow:
        reset = await uow.password_resets.get_by_id(reset_id)
        if reset is None or reset.sent_at is not None or not reset.is_valid(utcnow()):
            return
        user = await uow.users.get_by_email(reset.email)
        if user is None or not user.active:
            return
        reset.token_hash = token_hash(token)  # önce yazılır; giden bağlantı her zaman çalışır
        await uow.commit()
    minutes = int(VALID_FOR.total_seconds() // 60)
    await mailer.send(
        user.email,
        "Parola yenileme",
        f"Merhaba {user.name},\n\nYeni parola belirlemek için bağlantıyı açın:\n"
        # Belirteç # işaretinden sonradır: tarayıcı onu sunucuya göndermez, erişim kaydına düşmez.
        f"{site_url.rstrip('/')}/reset-password#{token}\n\n"
        f"Bağlantı, istediğiniz andan itibaren {minutes} dakika geçerlidir. Siz istemediyseniz bir şey yapmayın.\n",
    )
    async with uow:
        reset = await uow.password_resets.get_by_id(reset_id)
        if reset is not None:
            reset.sent_at = utcnow()
            await uow.commit()


async def reset_by_link(data: ResetByLinkIn, uow: UnitOfWork, hasher: PasswordHasher) -> None:
    """Bağlantı bir kez kullanılır; bütün oturumlar kapanır."""
    hashed_token = token_hash(data.token)
    async with uow:
        await _load_by_link(hashed_token, uow)  # geçersiz bağlantı için parola özeti hesaplanmaz
    password_hash = await hasher.hash(data.password)
    async with uow:
        user = await _load_by_link(hashed_token, uow)
        user.password_hash = password_hash
        await uow.sessions.delete_for_user(user.id)
        await uow.login_attempts.clear(user.email)
        await uow.password_resets.delete_for(user.email)
        await uow.commit()


async def _load_by_link(hashed_token: str, uow: UnitOfWork) -> User:
    reset = await uow.password_resets.get_by_token(hashed_token)
    user = await uow.users.lock_by_email(reset.email) if reset and reset.is_valid(utcnow()) else None
    # Kilit beklenirken bağlantı başka bir istekte kullanılmış olabilir.
    if user is None or not user.active or await uow.password_resets.get_by_token(hashed_token) is None:
        raise ResetLinkInvalid()
    return user


async def delete_expired(actor: Actor, uow: UnitOfWork) -> None:
    """Zamanlanmış temizlik: süresi dolan oturum, deneme sayacı ve parola bağlantısı."""
    if not access.can_run_system_jobs(actor):
        raise Forbidden()
    now = utcnow()
    async with uow:
        await uow.sessions.delete_expired(now)
        await uow.login_attempts.delete_expired(now)
        await uow.password_resets.delete_expired(now)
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
