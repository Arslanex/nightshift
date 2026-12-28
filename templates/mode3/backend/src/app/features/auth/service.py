import logging
import secrets
from datetime import timedelta

from app.core.actor import Actor
from app.core.clock import utcnow
from app.core.errors import AppError, Unauthorized
from app.core.ids import new_id
from app.domain import access
from app.domain.attempt import LINK, LOGIN, PASSWORD, TooManyAttempts
from app.domain.email_link import VALID_FOR, EmailLink, LinkInvalid, LinkPurpose
from app.domain.job import Job, JobKind
from app.domain.tenant import TenantNotFound, TenantNotSelected
from app.domain.user import Session, User, token_hash
from app.features.auth.schema import (
    ChangePasswordIn,
    CompleteSignupIn,
    CurrentTenantOut,
    EmailIn,
    LoginIn,
    ResetByLinkIn,
    SessionOut,
    SwitchTenantIn,
)
from app.infra.database.uow import PlatformUnitOfWork
from app.ports import Mailer, PasswordHasher

log = logging.getLogger("auth")


class LoginInvalid(AppError):
    """Adres yok ve parola yanlış aynı cevabı verir."""

    code = "login_invalid"
    kind = "unauthorized"
    message = "E-posta veya parola hatalı."


class PasswordWrong(AppError):
    code = "password_wrong"
    kind = "invalid"
    message = "Şu anki parola hatalı."


# --- oturum


async def login(
    data: LoginIn, old_token: str | None, uow: PlatformUnitOfWork, hasher: PasswordHasher, session_hours: int
) -> tuple[str, SessionOut]:
    """Oturum belirtecini ve oturum bilgisini döner. Belirteç yalnız burada düz metindir."""
    async with uow:
        allowed = await uow.attempts.register(LOGIN, data.email, utcnow())
        user = await uow.users.get_by_email(data.email)
        await uow.commit()
    if not allowed:
        raise TooManyAttempts()
    if not await hasher.verify(data.password, user.password_hash if user else None) or user is None:
        raise LoginInvalid()
    async with uow:
        # Parola hesaplanırken değişmiş olabilir; satır kilitlenip yeniden bakılır.
        current_user = await uow.users.get(user.id, for_update=True)
        if current_user is None or current_user.password_hash != user.password_hash:
            raise LoginInvalid()
        await uow.attempts.clear(LOGIN, data.email)
        token, session = await _open_session(current_user, old_token, uow, session_hours)
        out = await _session_out(current_user, session, uow)
        await uow.commit()
    log.info("giriş yapıldı: %s", current_user.id)
    return token, out


async def resolve_user(token: str, uow: PlatformUnitOfWork) -> str:
    async with uow:
        session = await uow.sessions.get_valid(token_hash(token), utcnow())
    if session is None:
        raise Unauthorized()
    return session.user_id


async def resolve_actor(token: str, uow: PlatformUnitOfWork) -> Actor:
    """Kurum içindeki her isteğin kapısı: oturum, üyelik ve kurumun durumu her seferinde yeniden okunur."""
    async with uow:
        session = await uow.sessions.get_valid(token_hash(token), utcnow())
        if session is None:
            raise Unauthorized()
        membership = await uow.memberships.find(session.user_id, session.tenant_id) if session.tenant_id else None
        if membership is None:
            raise TenantNotSelected()
        (await uow.tenants.get(membership.tenant_id)).ensure_active()
    return Actor(user_id=session.user_id, tenant_id=membership.tenant_id, role=membership.role)


async def current(token: str, uow: PlatformUnitOfWork) -> SessionOut:
    async with uow:
        session = await uow.sessions.get_valid(token_hash(token), utcnow())
        if session is None:
            raise Unauthorized()
        return await _session_out(await uow.users.get(session.user_id), session, uow)


async def switch_tenant(data: SwitchTenantIn, token: str, uow: PlatformUnitOfWork) -> SessionOut:
    async with uow:
        session = await uow.sessions.get_valid(token_hash(token), utcnow())
        if session is None:
            raise Unauthorized()
        if await uow.memberships.find(session.user_id, data.tenant_id) is None:
            raise TenantNotFound()  # üyesi olmadığı kurum ile olmayan kurum aynı cevabı verir
        (await uow.tenants.get(data.tenant_id)).ensure_active()
        session.tenant_id = data.tenant_id
        out = await _session_out(await uow.users.get(session.user_id), session, uow)
        await uow.commit()
    return out


async def logout(token: str, uow: PlatformUnitOfWork) -> None:
    async with uow:
        await uow.sessions.delete_token(token_hash(token))
        await uow.commit()


async def change_password(
    data: ChangePasswordIn, token: str, user_id: str, uow: PlatformUnitOfWork, hasher: PasswordHasher
) -> None:
    """Kullanıcı kendi parolasını değiştirir; diğer bütün oturumları kapanır."""
    async with uow:
        allowed = await uow.attempts.register(PASSWORD, user_id, utcnow())
        user = await uow.users.get(user_id)
        await uow.commit()
    if not allowed:
        raise TooManyAttempts()
    if user is None or not await hasher.verify(data.current_password, user.password_hash):
        raise PasswordWrong()
    hashed = await hasher.hash(data.new_password)
    async with uow:
        current_user = await uow.users.get(user_id, for_update=True)
        if current_user is None or current_user.password_hash != user.password_hash:
            raise PasswordWrong()
        current_user.password_hash = hashed
        await uow.attempts.clear(PASSWORD, user_id)
        await uow.sessions.delete_for_user(user_id, keep=token_hash(token))
        await uow.email_links.delete_for(current_user.email)
        await uow.attempts.clear(LINK, f"{LinkPurpose.PASSWORD}:{current_user.email}")
        await uow.commit()
    log.info("parola değişti: %s", user_id)


# --- e-postadaki bağlantı: hesap açma ve parola yenileme


async def request_link(data: EmailIn, purpose: LinkPurpose, uow: PlatformUnitOfWork) -> None:
    """Adres kayıtlı olsun olmasın aynı işi yapar ve aynı cevabı verir; kim olduğuna worker bakar."""
    now, link_id = utcnow(), new_id()
    async with uow:
        if await uow.attempts.register(LINK, f"{purpose}:{data.email}", now):
            uow.email_links.add(EmailLink(id=link_id, email=data.email, purpose=purpose, requested_at=now))
            uow.jobs.add(Job(id=new_id(), kind=JobKind.EMAIL_LINK, payload={"link_id": link_id}, run_at=now))
        await uow.commit()


async def send_link(link_id: str, uow: PlatformUnitOfWork, mailer: Mailer, site_url: str) -> None:
    """Worker çağırır. Tekrar çalışabilir: gönderilmiş bağlantı ikinci kez gönderilmez."""
    token, site = secrets.token_urlsafe(32), site_url.rstrip("/")
    async with uow:
        link = await uow.email_links.get_by_id(link_id)
        if link is None or link.sent_at is not None or not link.is_valid(utcnow()):
            return
        user = await uow.users.get_by_email(link.email)
        if link.purpose == LinkPurpose.PASSWORD and user is None:
            return
        link.token_hash = token_hash(token)  # önce yazılır; giden bağlantı her zaman çalışır
        await uow.commit()
    minutes = int(VALID_FOR.total_seconds() // 60)
    note = f"\n\nBağlantı {minutes} dakika geçerlidir. Siz istemediyseniz bir şey yapmayın.\n"
    # Belirteç # işaretinden sonradır: tarayıcı onu sunucuya göndermez, erişim kaydına düşmez.
    if link.purpose == LinkPurpose.PASSWORD:
        subject, body = "Parola yenileme", f"Yeni parola belirlemek için:\n{site}/reset-password#{token}{note}"
    elif user is None:
        subject, body = "Hesabınızı açın", f"Hesabınızı açmak için:\n{site}/signup#{token}{note}"
    else:  # ekran bunu söylemez; yalnız adresin sahibi öğrenir
        subject, body = "Zaten hesabınız var", f"Bu adresle bir hesabınız var. Giriş yapın:\n{site}/\n"
    await mailer.send(link.email, subject, body)
    async with uow:
        link = await uow.email_links.get_by_id(link_id)
        if link is not None:
            link.sent_at = utcnow()
            await uow.commit()


async def complete_signup(
    data: CompleteSignupIn, old_token: str | None, uow: PlatformUnitOfWork, hasher: PasswordHasher, session_hours: int
) -> tuple[str, SessionOut]:
    """Bağlantıyı açan kişi adresin sahibidir; hesap burada oluşur ve oturum açılır."""
    hashed_token = token_hash(data.token)
    async with uow:
        link = await uow.email_links.get_by_token(hashed_token, LinkPurpose.SIGNUP)
        if link is None or not link.is_valid(utcnow()):
            raise LinkInvalid()  # geçersiz bağlantı için parola özeti hesaplanmaz
    password_hash = await hasher.hash(data.password)
    async with uow:
        link = await uow.email_links.get_by_token(hashed_token, LinkPurpose.SIGNUP)  # adres benzersizdir; aynı anda gelenlerden biri geçer
        if link is None:
            raise LinkInvalid()
        user = User(id=new_id(), email=link.email, name=data.name, password_hash=password_hash, created_at=utcnow())
        if not await uow.users.add_if_new(user):
            raise LinkInvalid()
        await uow.email_links.delete_for(user.email)
        token, session = await _open_session(user, old_token, uow, session_hours)
        out = await _session_out(user, session, uow)
        await uow.commit()
    log.info("hesap açıldı: %s", user.id)
    return token, out


async def reset_by_link(
    data: ResetByLinkIn, old_token: str | None, uow: PlatformUnitOfWork, hasher: PasswordHasher
) -> None:
    """Bağlantı bir kez kullanılır; kişinin bütün oturumları ve bu tarayıcıda açık olan oturum kapanır."""
    hashed_token = token_hash(data.token)
    async with uow:
        await _user_by_link(hashed_token, uow)
    password_hash = await hasher.hash(data.password)
    async with uow:
        user = await _user_by_link(hashed_token, uow)
        user.password_hash = password_hash
        await uow.sessions.delete_for_user(user.id)
        await uow.attempts.clear(LOGIN, user.email)
        await uow.email_links.delete_for(user.email)
        await uow.attempts.clear(LINK, f"{LinkPurpose.PASSWORD}:{user.email}")  # yanlış yazdıysa hemen yeniden isteyebilir
        await uow.sessions.delete_token(token_hash(old_token or ""))
        await uow.commit()
    log.info("parola bağlantıyla yenilendi: %s", user.id)


async def _user_by_link(hashed_token: str, uow: PlatformUnitOfWork) -> User:
    link = await uow.email_links.get_by_token(hashed_token, LinkPurpose.PASSWORD)
    user = await uow.users.get_by_email(link.email, for_update=True) if link and link.is_valid(utcnow()) else None
    # Kilit beklenirken bağlantı başka bir istekte kullanılmış olabilir.
    if user is None or await uow.email_links.get_by_token(hashed_token, LinkPurpose.PASSWORD) is None:
        raise LinkInvalid()
    return user


async def delete_expired(uow: PlatformUnitOfWork) -> None:
    """Zamanlanmış temizlik: süresi dolan oturum, deneme sayacı, bağlantı ve davet."""
    now = utcnow()
    async with uow:
        await uow.sessions.delete_expired(now)
        await uow.attempts.delete_expired(now)
        await uow.email_links.delete_expired(now)
        await uow.invitations.delete_expired(now)
        await uow.commit()


# --- ortak


async def _open_session(
    user: User, old_token: str | None, uow: PlatformUnitOfWork, session_hours: int
) -> tuple[str, Session]:
    """Tek kurumu olan kişi o kurumla başlar; birden fazlaysa kendisi seçer.

    `old_token`: tarayıcıda duran önceki oturum. Çerezi değişeceği için çıkışla kapatılamazdı; burada biter.
    """
    await uow.sessions.delete_token(token_hash(old_token or ""))
    token = secrets.token_urlsafe(32)
    active = [tenant.id for _, tenant in await uow.memberships.list_for_user(user.id) if tenant.status == "active"]
    session = uow.sessions.add(
        Session(
            token_hash=token_hash(token),
            user_id=user.id,
            tenant_id=active[0] if len(active) == 1 else None,
            expires_at=utcnow() + timedelta(hours=session_hours),
        )
    )
    return token, session


async def _session_out(user: User, session: Session, uow: PlatformUnitOfWork) -> SessionOut:
    out = SessionOut(user_id=user.id, name=user.name, email=user.email, tenant=None)
    membership = await uow.memberships.find(user.id, session.tenant_id) if session.tenant_id else None
    tenant = await uow.tenants.get(membership.tenant_id) if membership else None
    if membership is None or tenant is None or tenant.status != "active":
        return out
    actor = Actor(user_id=user.id, tenant_id=tenant.id, role=membership.role)
    return out.model_copy(update={"tenant": CurrentTenantOut(
        id=tenant.id,
        name=tenant.name,
        role=membership.role,
        can_manage_members=access.can_manage_members(actor),
        can_archive_contacts=access.can_archive_contact(actor),
    )})
