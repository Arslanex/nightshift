from typing import Annotated

from fastapi import APIRouter, Query

from app.core.schema import VersionIn
from app.features.contacts import service
from app.features.contacts.schema import ContactListOut, ContactOut, CreateContactIn, ListContactsIn, UpdateContactIn
from app.interface.http.deps import CurrentActor, Uow

router = APIRouter(prefix="/contacts", tags=["contacts"])


@router.get("", response_model=ContactListOut)
async def list_contacts(data: Annotated[ListContactsIn, Query()], actor: CurrentActor, uow: Uow) -> ContactListOut:
    return await service.list_contacts(data, actor, uow)


@router.post("", response_model=ContactOut, status_code=201)
async def create(data: CreateContactIn, actor: CurrentActor, uow: Uow) -> ContactOut:
    return await service.create(data, actor, uow)


@router.get("/{contact_id}", response_model=ContactOut)
async def get(contact_id: str, actor: CurrentActor, uow: Uow) -> ContactOut:
    return await service.get(contact_id, actor, uow)


@router.put("/{contact_id}", response_model=ContactOut)
async def update(contact_id: str, data: UpdateContactIn, actor: CurrentActor, uow: Uow) -> ContactOut:
    return await service.update(contact_id, data, actor, uow)


@router.post("/{contact_id}/archive", response_model=ContactOut)
async def archive(contact_id: str, data: VersionIn, actor: CurrentActor, uow: Uow) -> ContactOut:
    return await service.archive(contact_id, data, actor, uow)
