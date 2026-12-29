from app.core.actor import Actor
from app.core.clock import utcnow
from app.core.errors import Forbidden, StaleRecord
from app.core.ids import new_id
from app.core.schema import VersionIn
from app.domain import access
from app.domain.contact import Contact, ContactNotFound
from app.features.contacts.schema import ContactListOut, ContactOut, CreateContactIn, ListContactsIn, UpdateContactIn
from app.infra.database.uow import UnitOfWork


async def create(data: CreateContactIn, actor: Actor, uow: UnitOfWork) -> ContactOut:
    if not access.can_create_contact(actor):
        raise Forbidden()
    async with uow:
        contact = uow.contacts.add(Contact(
            id=new_id(), tenant_id=actor.tenant_id, name=data.name, email=data.email, owner_id=actor.user_id
        ))
        await uow.commit()
    return ContactOut.model_validate(contact)


async def list_contacts(data: ListContactsIn, actor: Actor, uow: UnitOfWork) -> ContactListOut:
    scope = access.contact_scope(actor)
    async with uow:
        contacts = await uow.contacts.list_scoped(scope, data.limit, data.offset)
        total = await uow.contacts.count_scoped(scope)
    return ContactListOut(items=[ContactOut.model_validate(c) for c in contacts], total=total)


async def get(contact_id: str, actor: Actor, uow: UnitOfWork) -> ContactOut:
    async with uow:
        contact = await uow.contacts.get(contact_id)
    if contact is None or not access.can_view_contact(actor, contact):
        raise ContactNotFound()
    return ContactOut.model_validate(contact)


async def update(contact_id: str, data: UpdateContactIn, actor: Actor, uow: UnitOfWork) -> ContactOut:
    async with uow:
        contact = await uow.contacts.get(contact_id)
        if contact is None or not access.can_view_contact(actor, contact):
            raise ContactNotFound()
        if not access.can_change_contact(actor, contact):
            raise Forbidden()
        if contact.version != data.version:
            raise StaleRecord()
        contact.ensure_open()
        contact.name, contact.email = data.name, data.email
        await uow.commit()
    return ContactOut.model_validate(contact)


async def archive(contact_id: str, data: VersionIn, actor: Actor, uow: UnitOfWork) -> ContactOut:
    async with uow:
        contact = await uow.contacts.get(contact_id)
        if contact is None or not access.can_view_contact(actor, contact):
            raise ContactNotFound()
        if not access.can_archive_contact(actor):
            raise Forbidden()
        if contact.version != data.version:
            raise StaleRecord()
        contact.archive(utcnow())
        await uow.commit()
    return ContactOut.model_validate(contact)
