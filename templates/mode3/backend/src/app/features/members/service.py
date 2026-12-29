from dataclasses import replace

from app.core.actor import Actor
from app.core.clock import utcnow
from app.core.errors import AppError, Forbidden, StaleRecord
from app.core.ids import new_id
from app.domain import access
from app.domain.attempt import INVITE_ADDRESS, INVITE_SENDER, TooManyAttempts
from app.domain.job import Job, JobKind
from app.domain.membership import Invitation, InvitationNotFound, MemberNotFound, Membership
from app.features.members.schema import (
    InvitationListOut,
    InvitationOut,
    InviteMemberIn,
    ListMembersIn,
    MemberListOut,
    MemberOut,
    MyInvitationListOut,
    MyInvitationOut,
    RemoveMemberIn,
    SetRoleIn,
)
from app.infra.database.uow import PlatformUnitOfWork, UnitOfWork
from app.ports import Mailer


class AlreadyMember(AppError):
    code = "already_member"
    kind = "conflict"
    message = "Bu kişi zaten üye."


class InvitationPending(AppError):
    code = "invitation_pending"
    kind = "conflict"
    message = "Bu adrese gönderilmiş bir davet bekliyor."


class SuccessorRequired(AppError):
    code = "successor_required"
    kind = "conflict"
    message = "Üyenin kişileri var; devralacak üyeyi seçin."


async def list_members(data: ListMembersIn, actor: Actor, uow: UnitOfWork) -> MemberListOut:
    if not access.can_manage_members(actor):
        raise Forbidden()
    async with uow:
        rows = await uow.members.list_page(data.limit, data.offset)
        total = await uow.members.count()
    return MemberListOut(items=[_out(member, user) for member, user in rows], total=total)


async def set_role(member_id: str, data: SetRoleIn, actor: Actor, uow: UnitOfWork) -> MemberOut:
    async with uow:
        member, other_admins = await _load(member_id, data.version, actor, uow)
        member.change_role(data.role, other_admins)
        _, user = await uow.members.get_with_user(member.id)
        await uow.commit()
    return _out(member, user)


async def remove(member_id: str, data: RemoveMemberIn, actor: Actor, uow: UnitOfWork) -> None:
    """Çıkarılan üyenin kayıtları sahipsiz kalmaz. Üyelik her istekte yeniden okunduğu için erişimi o an biter."""
    async with uow:
        member, other_admins = await _load(member_id, data.version, actor, uow)
        member.ensure_admin_remains(other_admins)
        if data.successor_id is not None:
            successor = await uow.members.get(data.successor_id)
            if successor is None or successor.id == member.id:
                raise MemberNotFound()
            await uow.contacts.transfer(member.user_id, successor.user_id)
        elif await uow.contacts.count_owned(member.user_id) > 0:
            raise SuccessorRequired()
        _, user = await uow.members.get_with_user(member.id)
        await uow.invitations.delete_for_email(user.email)  # bekleyen davetle geri dönemez
        await uow.members.delete(member)
        await uow.commit()


async def _lock_tenant(actor: Actor, uow: UnitOfWork) -> None:
    """Kurumu kilitler ve yapanın yetkisine kilitten sonra yeniden bakar: beklerken yetkisi alınmış olabilir."""
    if not access.can_manage_members(actor):
        raise Forbidden()
    await uow.tenant.lock()
    me = await uow.members.find_user(actor.user_id)
    if me is None or not access.can_manage_members(replace(actor, role=me.role)):
        raise Forbidden()


async def _load(member_id: str, version: int, actor: Actor, uow: UnitOfWork) -> tuple[Membership, int]:
    """Değiştirilecek üye ve ondan başka kaç yönetici olduğu."""
    await _lock_tenant(actor, uow)
    member = await uow.members.get(member_id)
    if member is None:
        raise MemberNotFound()
    if member.version != version:
        raise StaleRecord()
    return member, await uow.members.count_other_admins(member.id)


async def invite(data: InviteMemberIn, actor: Actor, uow: UnitOfWork) -> InvitationOut:
    now = utcnow()
    invitation = Invitation(id=new_id(), email=data.email, role=data.role, created_at=now)
    async with uow:
        await _lock_tenant(actor, uow)
        if await uow.members.is_member(data.email):
            raise AlreadyMember()
        # Davet, yabancı birine bizim adresimizden e-posta gönderir; iptal edip yeniden davet etmek sınırı sıfırlamaz.
        for limit, key in ((INVITE_ADDRESS, data.email), (INVITE_SENDER, actor.user_id)):
            if not await uow.attempts.register(limit, key, now):
                raise TooManyAttempts()
        if not await uow.invitations.add_if_new(invitation, now):
            raise InvitationPending()
        uow.jobs.add(Job(id=new_id(), kind=JobKind.INVITATION, payload={"invitation_id": invitation.id}, run_at=now))
        await uow.commit()
    return InvitationOut.model_validate(invitation)


async def list_invitations(actor: Actor, uow: UnitOfWork) -> InvitationListOut:
    if not access.can_manage_members(actor):
        raise Forbidden()
    async with uow:
        invitations = await uow.invitations.list_all()
    items = [InvitationOut.model_validate(i) for i in invitations if i.is_valid(utcnow())]
    return InvitationListOut(items=items, total=len(items))


async def cancel_invitation(invitation_id: str, actor: Actor, uow: UnitOfWork) -> None:
    async with uow:
        await _lock_tenant(actor, uow)
        invitation = await uow.invitations.get(invitation_id)
        if invitation is None:
            raise InvitationNotFound()
        await uow.invitations.delete(invitation)
        await uow.commit()


async def send_invitation(invitation_id: str, actor: Actor, uow: UnitOfWork, mailer: Mailer, site_url: str) -> None:
    """Worker çağırır. Tekrar çalışabilir: gönderilmiş davet ikinci kez gönderilmez."""
    if not access.can_run_system_jobs(actor):
        raise Forbidden()
    async with uow:
        invitation = await uow.invitations.get(invitation_id)
        if invitation is None or invitation.sent_at is not None:
            return
        tenant = await uow.tenant.get()
    await mailer.send(
        invitation.email,
        "Bir kuruma davet edildiniz",  # kurumun adını kullanan yazar; konu satırına girmez
        f"\"{tenant.name}\" adlı kurum sizi üye olarak davet etti. Tanımıyorsanız bir şey yapmayın.\n\nBu adresle giriş yapın; hesabınız yoksa bu adresle açın. "
        f"Daveti girişten sonra kabul edebilirsiniz:\n{site_url.rstrip('/')}/\n",
    )
    async with uow:
        invitation = await uow.invitations.get(invitation_id)
        if invitation is not None:
            invitation.sent_at = utcnow()
            await uow.commit()


# --- davet edilen kişi: henüz üye değildir, bu yüzden kurum kapsamı yoktur


async def list_my_invitations(user_id: str, uow: PlatformUnitOfWork) -> MyInvitationListOut:
    async with uow:
        user = await uow.users.get(user_id)
        rows = await uow.invitations.list_for_email(user.email, utcnow())
    items = [MyInvitationOut(id=i.id, tenant_name=tenant.name, role=i.role) for i, tenant in rows]
    return MyInvitationListOut(items=items, total=len(items))


async def accept_invitation(invitation_id: str, user_id: str, uow: PlatformUnitOfWork) -> None:
    async with uow:
        user = await uow.users.get(user_id)
        invitation = await uow.invitations.get_for_email(invitation_id, user.email)
        if invitation is not None:
            await uow.tenants.lock(invitation.tenant_id)  # beklerken iptal edilmiş olabilir; yeniden okunur
            invitation = await uow.invitations.get_for_email(invitation_id, user.email, for_update=True)
        if invitation is None or not invitation.is_valid(utcnow()):
            raise InvitationNotFound()  # başkasının daveti ile olmayan davet aynı cevabı verir
        await uow.memberships.add_if_new(
            Membership(id=new_id(), tenant_id=invitation.tenant_id, user_id=user.id, role=invitation.role)
        )
        await uow.invitations.delete(invitation)
        await uow.commit()


def _out(member: Membership, user) -> MemberOut:
    return MemberOut(
        id=member.id, user_id=user.id, name=user.name, email=user.email, role=member.role, version=member.version
    )
