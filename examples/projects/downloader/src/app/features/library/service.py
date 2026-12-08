from app.infra.objects import ObjectsClient
from app.infra.store import Media, MediaRepo

from .errors import LibraryError
from .errors import LibraryErrorCode as Code
from .schema import LinkOut, MediaIn, MediaOut, MediaPageOut


def _out(row: Media) -> MediaOut:
    return MediaOut(id=row.id, title=row.title, seconds=row.seconds)


class LibraryService:
    def __init__(self, media: MediaRepo, objects: ObjectsClient) -> None:
        self.media = media
        self.objects = objects

    async def browse(self, limit: int = 20) -> MediaPageOut:
        rows = await self.media.newest(limit)
        return MediaPageOut(items=[_out(r) for r in rows])

    async def link(self, media_id: str) -> LinkOut:
        row = await self.media.get(media_id)
        if row is None:
            raise LibraryError(Code.not_found)
        return LinkOut(url=await self.objects.signed_url(row.key))

    async def add(self, data: MediaIn) -> MediaOut:
        row = await self.media.add(Media(title=data.title, key=data.key, seconds=data.seconds))
        return _out(row)
