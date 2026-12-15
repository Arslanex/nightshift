"""Kitaplık uçları: girdi -> LibraryService -> çıktı."""

from fastapi import APIRouter, Depends

from app.bootstrap import Container
from app.interface.http.deps import container

router = APIRouter(prefix="/library")


@router.get("", operation_id="library_browse")
async def browse(limit: int = 20, c: Container = Depends(container)):
    return await c.library.browse(limit)


@router.get("/{media_id}/link", operation_id="library_link")
async def link(media_id: str, c: Container = Depends(container)):
    return await c.library.link(media_id)
