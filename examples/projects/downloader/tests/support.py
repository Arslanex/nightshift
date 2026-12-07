import asyncio

from app.bootstrap import build
from app.config.settings import Settings
from app.core.errors import AppError
from app.features.downloads.schema import DownloadIn
from app.infra.fetcher import FetcherClient, VideoInfo

URL = "https://youtu.be/abcdef123"
LONG = "https://youtu.be/longlong99"
BROKEN = "https://youtu.be/broken0001"


def kit():
    fetcher = FetcherClient({URL: VideoInfo("Kedi", 60), LONG: VideoInfo("Uzun", 99999), BROKEN: VideoInfo("Bozuk", 30)},
                            broken={BROKEN})
    return build(Settings(max_seconds=3600), fetcher)


def run(coro):
    return asyncio.run(coro)


def raises(code, coro):
    try:
        run(coro)
    except AppError as exc:
        assert exc.code == code, exc.code
        return
    raise AssertionError(f"{code} bekleniyordu")
