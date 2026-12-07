from app.infra.objects import ObjectsClient
from app.infra.store import MediaRepo

from .errors import LibraryError
from .errors import LibraryErrorCode as Code
from .schema import LinkOut, MediaOut, MediaPage


class LibraryService:
    def __init__(self, media: MediaRepo, objects: ObjectsClient) -> None:
        self.media = media
        self.objects = objects

    async def browse(self, limit: int = 20) -> MediaPage:
        rows = await self.media.newest(limit)
        return MediaPage(items=[MediaOut(id=r["id"], title=r["title"], seconds=r["seconds"]) for r in rows])

    async def link(self, media_id: str) -> LinkOut:
        row = await self.media.get(media_id)
        if row is None:
            raise LibraryError(Code.not_found)
        return LinkOut(url=await self.objects.signed_url(row["key"]))

    async def add(self, title: str, key: str, seconds: int) -> MediaOut:
        row = await self.media.add(title, key, seconds)
        return MediaOut(id=row["id"], title=title, seconds=seconds)
