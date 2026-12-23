import logging

from app.core.clock import utcnow
from app.core.errors import AppError
from app.core.ids import new_id
from app.domain.issue import Issue, IssueStatus
from app.domain.ports import Mailer, UnitOfWork
from app.features.issues.schema import CreateDraftIn, IssueListOut, IssueOut

log = logging.getLogger(__name__)


class IssueNotFound(AppError):
    code = "issue_not_found"
    kind = "not_found"
    message = "Bülten bulunamadı."


async def list_published(limit: int, offset: int, uow: UnitOfWork) -> IssueListOut:
    async with uow:
        issues = await uow.issues.list_published(limit, offset)
    return IssueListOut(items=[IssueOut.model_validate(i) for i in issues])


async def get_published(issue_id: str, uow: UnitOfWork) -> IssueOut:
    async with uow:
        issue = await uow.issues.get(issue_id)
    if issue is None or not issue.is_public:  # taslağın varlığı belli edilmez
        raise IssueNotFound()
    return IssueOut.model_validate(issue)


async def create_draft(data: CreateDraftIn, uow: UnitOfWork) -> IssueOut:
    issue = Issue(id=new_id(), title=data.title, body=data.body, status=IssueStatus.DRAFT)
    async with uow:
        await uow.issues.save(issue)
        await uow.commit()
    return IssueOut.model_validate(issue)


async def publish(issue_id: str, uow: UnitOfWork) -> IssueOut:
    async with uow:
        issue = await uow.issues.get(issue_id)
        if issue is None:
            raise IssueNotFound()
        published = issue.publish(utcnow())
        await uow.issues.save(published)
        await uow.deliveries.create_for_active_subscribers(published.id)
        await uow.commit()
    return IssueOut.model_validate(published)


async def send_pending(uow: UnitOfWork, mailer: Mailer, site_url: str, limit: int = 500) -> int:
    """Bekleyen gönderimleri yollar. Yeniden çalıştırılabilir: gönderilmiş satıra dokunmaz."""
    async with uow:
        batch = []
        for delivery in await uow.deliveries.list_pending(limit):
            issue = await uow.issues.get(delivery.issue_id)
            subscriber = await uow.subscribers.get(delivery.subscriber_id)
            if issue and subscriber and subscriber.is_active:
                batch.append((delivery, issue, subscriber))

    sent = 0
    for delivery, issue, subscriber in batch:
        link = f"{site_url}/unsubscribe?token={subscriber.unsubscribe_token}"
        try:  # dış çağrı transaction dışında
            await mailer.send(subscriber.email, issue.title, f"{issue.body}\n\nÇıkmak için: {link}")
        except Exception:
            log.exception("gönderim başarısız: issue=%s", issue.id)  # satır pending kalır
            continue
        async with uow:
            await uow.deliveries.save(delivery.mark_sent(utcnow()))
            await uow.commit()
        sent += 1
    return sent
