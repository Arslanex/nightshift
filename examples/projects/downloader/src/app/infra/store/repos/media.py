import itertools

from ..tenant import TenantRepo

_ids = itertools.count(1)


class MediaRepo(TenantRepo):
    collection = "media"

    async def add(self, title: str, key: str, seconds: int) -> dict:
        n = next(_ids)
        return self.put({"id": f"m{n}", "title": title, "key": key, "seconds": seconds, "created_at": n})

    async def newest(self, limit: int) -> list[dict]:
        return sorted(self.rows(), key=lambda r: r["created_at"], reverse=True)[:limit]

    async def get(self, media_id: str) -> dict | None:
        return next((r for r in self.rows() if r["id"] == media_id), None)
