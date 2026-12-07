import itertools

from ..tenant import TenantRepo

_ids = itertools.count(1)


class DownloadsRepo(TenantRepo):
    collection = "downloads"

    async def pending_for(self, url: str) -> dict | None:
        return next((r for r in self.rows() if r["url"] == url and r["status"] in ("queued", "running")), None)

    async def add(self, url: str, title: str, seconds: int, fmt: str) -> dict:
        return self.put({"id": f"d{next(_ids)}", "url": url, "title": title, "seconds": seconds, "format": fmt,
                         "status": "queued", "media_id": None, "error": None})

    async def get(self, download_id: str) -> dict | None:
        return next((r for r in self.rows() if r["id"] == download_id), None)

    async def set_status(self, download_id: str, status: str, **fields) -> dict | None:
        row = await self.get(download_id)
        if row is not None:
            row.update(status=status, **fields)
        return row
