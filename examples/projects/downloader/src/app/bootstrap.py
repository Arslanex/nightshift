"""Bileşim kökü: süreç ömürlü istemcileri ve servisleri bir kez kurar."""
from dataclasses import dataclass

from app.config.settings import Settings
from app.features.downloads import DownloadsService
from app.features.library import LibraryService
from app.infra.fetcher import FetcherClient
from app.infra.objects import ObjectsClient
from app.infra.store import DownloadsRepo, JobQueue, MediaRepo, StoreClient
from app.infra.transcoder import TranscoderClient


@dataclass
class Container:
    downloads: DownloadsService
    library: LibraryService
    queue: JobQueue


def build(settings: Settings | None = None, fetcher: FetcherClient | None = None) -> Container:
    settings = settings or Settings()
    store = StoreClient()
    objects = ObjectsClient(settings.bucket)
    library = LibraryService(MediaRepo(store), objects)
    queue = JobQueue(store)
    downloads = DownloadsService(settings, DownloadsRepo(store), queue, fetcher or FetcherClient(), TranscoderClient(),
                                 objects, library)
    return Container(   # her alan kendi satırında (kayıt dosyası: yalnız satır eklenir)
        downloads=downloads,
        library=library,
        queue=queue,
    )
