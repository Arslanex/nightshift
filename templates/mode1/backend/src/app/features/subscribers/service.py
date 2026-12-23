import secrets

from app.core.clock import utcnow
from app.core.errors import AppError
from app.core.ids import new_id
from app.domain.ports import UnitOfWork
from app.domain.subscriber import Subscriber, SubscriberEmailTaken, SubscriberStatus
from app.features.subscribers.schema import SubscribeIn, UnsubscribeIn


class UnsubscribeTokenInvalid(AppError):
    code = "unsubscribe_token_invalid"
    kind = "not_found"
    message = "Bağlantı geçersiz."


async def subscribe(data: SubscribeIn, uow: UnitOfWork) -> None:
    """Adres kayıtlı olsa da aynı biçimde biter; uç kimin abone olduğunu söylemez."""
    async with uow:
        existing = await uow.subscribers.get_by_email(data.email)
        if existing is None:
            try:
                await uow.subscribers.add(
                    Subscriber(
                        id=new_id(),
                        email=data.email,
                        status=SubscriberStatus.ACTIVE,
                        unsubscribe_token=secrets.token_urlsafe(32),
                        created_at=utcnow(),
                    )
                )
            except SubscriberEmailTaken:
                pass  # aynı anda gelen ikinci istek: satır zaten var
        elif not existing.is_active:
            await uow.subscribers.save(existing.reactivate())
        await uow.commit()


async def unsubscribe(data: UnsubscribeIn, uow: UnitOfWork) -> None:
    async with uow:
        subscriber = await uow.subscribers.get_by_token(data.token)
        if subscriber is None:
            raise UnsubscribeTokenInvalid()
        await uow.subscribers.save(subscriber.unsubscribe())
        await uow.deliveries.delete_pending_for(subscriber.id)  # çıkmış aboneye bülten gitmez
        await uow.commit()
