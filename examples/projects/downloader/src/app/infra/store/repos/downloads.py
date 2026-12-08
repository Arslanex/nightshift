import itertools

from ..collections.downloads import Download
from ..tenant import TenantRepo

_ids = itertools.count(1)


class DownloadsRepo(TenantRepo):
    collection = "downloads"

    async def pending_for(self, url: str) -> Download | None:
        return next((r for r in self.rows() if r.url == url and r.status in ("queued", "running")), None)

    async def add(self, download: Download) -> Download:
        download.id = f"d{next(_ids)}"
        return self.put(download)

    async def get(self, download_id: str) -> Download | None:
        return next((r for r in self.rows() if r.id == download_id), None)

    async def save(self, download: Download) -> Download:
        return download  # bellek içi: nesne zaten koleksiyonda; gerçek depoda koşullu güncelleme
