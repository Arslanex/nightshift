from app.config.settings import Settings
from app.features.library import LibraryService, MediaIn
from app.infra.fetcher import FetcherClient, FetchError
from app.infra.objects import ObjectsClient
from app.infra.store import Download, DownloadsRepo, JobQueue
from app.infra.transcoder import TranscoderClient
from app.lib.media_plan import PlanError, make_plan
from app.lib.windows import WindowEngine, WindowRequest

from .errors import DownloadsError
from .errors import DownloadsErrorCode as Code
from .schema import DownloadIn, DownloadOut

JOB_KIND = "download"


def _out(row: Download) -> DownloadOut:
    return DownloadOut(id=row.id, status=row.status, title=row.title, media_id=row.media_id)


class DownloadsService:
    def __init__(self, settings: Settings, downloads: DownloadsRepo, queue: JobQueue, fetcher: FetcherClient,
                 transcoder: TranscoderClient, objects: ObjectsClient, library: LibraryService,
                 windows: WindowEngine) -> None:
        self.settings = settings
        self.downloads = downloads
        self.queue = queue
        self.fetcher = fetcher
        self.transcoder = transcoder
        self.objects = objects
        self.library = library
        self.windows = windows

    async def request(self, data: DownloadIn) -> DownloadOut:
        try:
            plan = make_plan(data.url, data.quality)
        except PlanError:
            raise DownloadsError(Code.invalid_url) from None
        existing = await self.downloads.pending_for(plan.url)
        if existing:
            return _out(existing)
        try:
            info = await self.fetcher.probe(plan.url)
        except FetchError:
            raise DownloadsError(Code.invalid_url) from None
        window = self.windows.evaluate(WindowRequest(seconds=info.seconds, limit=self.settings.max_seconds))
        if not window.allowed:
            raise DownloadsError(Code.too_long)
        row = await self.downloads.add(Download(url=plan.url, title=info.title, seconds=info.seconds, format=plan.format))
        await self.queue.push(JOB_KIND, row.id)
        return _out(row)

    async def run(self, download_id: str) -> None:
        row = await self.downloads.get(download_id)
        if row is None or row.status == "cancelled":
            return None
        row.status = "running"
        await self.downloads.save(row)
        try:
            raw = await self.fetcher.download(row.url, row.format)
        except FetchError:
            row.status, row.error = "failed", Code.fetch_failed.value
            await self.downloads.save(row)
            raise DownloadsError(Code.fetch_failed) from None
        try:
            data = await self.transcoder.convert(raw, row.format)
            key = await self.objects.put(f"{download_id}.{row.format}", data)
            media = await self.library.add(MediaIn(title=row.title, key=key, seconds=row.seconds))
        except Exception:
            row.status, row.error = "failed", Code.fetch_failed.value
            await self.downloads.save(row)
            raise
        row.status, row.media_id = "done", media.id
        await self.downloads.save(row)

    async def get(self, download_id: str) -> DownloadOut:
        row = await self.downloads.get(download_id)
        if row is None:
            raise DownloadsError(Code.not_found)
        return _out(row)

    async def cancel(self, download_id: str) -> DownloadOut:
        row = await self.downloads.get(download_id)
        if row is None:
            raise DownloadsError(Code.not_found)
        if row.status in ("done", "failed"):
            raise DownloadsError(Code.already_finished)
        row.status = "cancelled"
        return _out(await self.downloads.save(row))
