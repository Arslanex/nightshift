from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.domain.ports import Mailer
from app.features.issues import service
from app.features.issues.schema import CreateDraftIn, IssueListOut, IssueOut
from app.interface.http.deps import Uow, get_mailer, get_site_url, require_editor

public = APIRouter(prefix="/issues", tags=["issues"])
editor = APIRouter(prefix="/issues", tags=["issues"], dependencies=[Depends(require_editor)])


@public.get("", response_model=IssueListOut)
async def list_issues(
    uow: Uow,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IssueListOut:
    return await service.list_published(limit, offset, uow)


@public.get("/{issue_id}", response_model=IssueOut)
async def get_issue(issue_id: str, uow: Uow) -> IssueOut:
    return await service.get_published(issue_id, uow)


@editor.post("", response_model=IssueOut, status_code=201)
async def create_draft(data: CreateDraftIn, uow: Uow) -> IssueOut:
    return await service.create_draft(data, uow)


@editor.post("/{issue_id}/publish", response_model=IssueOut)
async def publish(
    issue_id: str,
    uow: Uow,
    background: BackgroundTasks,
    mailer: Annotated[Mailer, Depends(get_mailer)],
    site_url: Annotated[str, Depends(get_site_url)],
) -> IssueOut:
    out = await service.publish(issue_id, uow)
    background.add_task(service.send_pending, uow, mailer, site_url)
    return out
