from app.core.actor import Actor
from app.core.clock import utcnow
from app.core.errors import AppError, Forbidden, StaleRecord
from app.core.ids import new_id
from app.core.schema import VersionIn
from app.domain import access
from app.domain.attempt import LINK, LOGIN
from app.domain.user import User, UserNotFound
from app.features.users.schema import (
    CreateUserIn,
    ListUsersIn,
    RecoverPasswordIn,
    ResetPasswordIn,
    SetRoleIn,
    UserListOut,
    UserOut,
)
from app.infra.database.uow import UnitOfWork
from app.ports import PasswordHasher


class EmailTaken(AppError):
    code = "email_taken"
    kind = "conflict"
    message = "Bu e-posta kayıtlı."


async def create(data: CreateUserIn, actor: Actor, uow: UnitOfWork, hasher: PasswordHasher) -> UserOut:
    if not access.can_manage_users(actor):
        raise Forbidden()
    user = User(
        id=new_id(),
        email=data.email,
        name=data.name,
        role=data.role,
        active=True,
        password_hash=await hasher.hash(data.password),
        created_at=utcnow(),
    )
    async with uow:
        await _lock(None, actor, uow)
        if not await uow.users.add_if_new(user):
            raise EmailTaken()
        await uow.commit()
    return UserOut.model_validate(user)


async def list_users(data: ListUsersIn, actor: Actor, uow: UnitOfWork) -> UserListOut:
    if not access.can_manage_users(actor):
        raise Forbidden()
    async with uow:
        users = await uow.users.list_page(data.limit, data.offset)
        total = await uow.users.count()
    return UserListOut(items=[UserOut.model_validate(u) for u in users], total=total)


async def set_role(user_id: str, data: SetRoleIn, actor: Actor, uow: UnitOfWork) -> UserOut:
    async with uow:
        user, other_admins = await _load(user_id, data.version, actor, uow)
        user.change_role(data.role, other_admins)
        await uow.commit()
    return UserOut.model_validate(user)


async def deactivate(user_id: str, data: VersionIn, actor: Actor, uow: UnitOfWork) -> UserOut:
    async with uow:
        user, other_admins = await _load(user_id, data.version, actor, uow)
        user.deactivate(other_admins)
        await uow.sessions.delete_for_user(user.id)  # açık oturumları aynı anda biter
        await uow.commit()
    return UserOut.model_validate(user)


async def activate(user_id: str, data: VersionIn, actor: Actor, uow: UnitOfWork) -> UserOut:
    async with uow:
        user, _ = await _load(user_id, data.version, actor, uow)
        user.active = True
        await uow.commit()
    return UserOut.model_validate(user)


async def reset_password(
    user_id: str, data: ResetPasswordIn, actor: Actor, uow: UnitOfWork, hasher: PasswordHasher
) -> UserOut:
    if not access.can_manage_users(actor):
        raise Forbidden()
    hashed = await hasher.hash(data.password)
    async with uow:
        user, _ = await _load(user_id, data.version, actor, uow)
        await _set_password(user, hashed, uow)
        await uow.commit()
    return UserOut.model_validate(user)


async def recover_password(data: RecoverPasswordIn, actor: Actor, uow: UnitOfWork, hasher: PasswordHasher) -> UserOut:
    """Yöneticinin kendisi içeride değilse sunucudan çalıştırılır."""
    if not access.can_manage_users(actor):
        raise Forbidden()
    hashed = await hasher.hash(data.password)
    async with uow:
        user = await uow.users.lock_by_email(data.email)
        if user is None:
            raise UserNotFound()
        await _set_password(user, hashed, uow)
        await uow.commit()
    return UserOut.model_validate(user)


async def _set_password(user: User, hashed: str, uow: UnitOfWork) -> None:
    """Eski parolayla açılmış oturumlar ve bekleyen bağlantı biter, giriş kilidi kalkar. Kapalı hesap kapalı kalır."""
    user.password_hash = hashed
    await uow.sessions.delete_for_user(user.id)
    await uow.attempts.clear(LOGIN, user.email)
    await uow.password_resets.delete_for(user.email)
    await uow.attempts.clear(LINK, user.email)


async def _lock(user_id: str | None, actor: Actor, uow: UnitOfWork) -> list[User]:
    """Yöneticileri ve değiştirilecek kullanıcıyı kilitler, yapanın yetkisine kilitten sonra yeniden bakar: beklerken yetkisi alınmış olabilir."""
    locked = await uow.users.lock_admins_and(user_id)
    if actor != Actor.system():
        me = await uow.users.get(actor.user_id)
        if me is None or not me.active:
            raise Forbidden()
        actor = Actor(user_id=me.id, role=me.role)
    if not access.can_manage_users(actor):
        raise Forbidden()
    return locked


async def _load(user_id: str, version: int, actor: Actor, uow: UnitOfWork) -> tuple[User, int]:
    """Değiştirilecek kullanıcı ve ondan başka kaç etkin yönetici olduğu."""
    locked = await _lock(user_id, actor, uow)
    user = next((u for u in locked if u.id == user_id), None)
    if user is None:
        raise UserNotFound()
    if user.version != version:
        raise StaleRecord()
    return user, sum(u.id != user.id for u in locked)  # kilitlenen diğerlerinin hepsi etkin yöneticidir
