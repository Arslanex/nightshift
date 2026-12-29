import secrets

from app.core.clock import utcnow
from app.core.errors import AppError
from app.core.ids import new_id
from app.domain.subscriber import Subscriber, SubscriberStatus
from app.features.subscribers.schema import SubscribeIn, UnsubscribeIn
from app.infra.database.uow import UnitOfWork


class UnsubscribeTokenInvalid(AppError):
    code = "unsubscribe_token_invalid"
    kind = "not_found"
    message = "Bağlantı geçersiz."


async def subscribe(data: SubscribeIn, uow: UnitOfWork) -> None:
    """Adres kayıtlı olsa da aynı biçimde biter; uç kimin abone olduğunu söylemez."""
    async with uow:
        existing = await uow.subscribers.get_by_email(data.email)
        if existing is None:
            # Aynı anda gelen ikinci istekte satır zaten vardır; sonuç değişmez.
            await uow.subscribers.add_if_new(
                Subscriber(
                    id=new_id(),
                    email=data.email,
                    status=SubscriberStatus.ACTIVE,
                    unsubscribe_token=secrets.token_urlsafe(32),
                    created_at=utcnow(),
                )
            )
        else:
            existing.status = SubscriberStatus.ACTIVE
        await uow.commit()


async def unsubscribe(data: UnsubscribeIn, uow: UnitOfWork) -> None:
    async with uow:
        subscriber = await uow.subscribers.get_by_token(data.token)
        if subscriber is None:
            raise UnsubscribeTokenInvalid()
        subscriber.status = SubscriberStatus.UNSUBSCRIBED
        await uow.deliveries.delete_pending_for(subscriber.id)  # çıkmış aboneye bülten gitmez
        await uow.commit()
