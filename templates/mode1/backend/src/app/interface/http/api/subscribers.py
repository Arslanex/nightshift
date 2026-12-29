from fastapi import APIRouter

from app.features.subscribers import service
from app.features.subscribers.schema import SubscribeIn, UnsubscribeIn
from app.interface.http.deps import Uow

router = APIRouter(prefix="/subscribers", tags=["subscribers"])


@router.post("", status_code=204)
async def subscribe(data: SubscribeIn, uow: Uow) -> None:
    await service.subscribe(data, uow)


@router.post("/unsubscribe", status_code=204)
async def unsubscribe(data: UnsubscribeIn, uow: Uow) -> None:
    await service.unsubscribe(data, uow)
