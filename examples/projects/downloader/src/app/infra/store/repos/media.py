import itertools

from ..collections.media import Media
from ..tenant import TenantRepo

_ids = itertools.count(1)


class MediaRepo(TenantRepo):
    collection = "media"

    async def add(self, media: Media) -> Media:
        media.created_at = next(_ids)
        media.id = f"m{media.created_at}"
        return self.put(media)

    async def newest(self, limit: int) -> list[Media]:
        return sorted(self.rows(), key=lambda r: r.created_at, reverse=True)[:limit]

    async def get(self, media_id: str) -> Media | None:
        return next((r for r in self.rows() if r.id == media_id), None)
