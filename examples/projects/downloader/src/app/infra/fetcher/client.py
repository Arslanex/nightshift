from dataclasses import dataclass


class FetchError(Exception):
    """Dış sistem hatası: video çekilemedi."""


@dataclass(frozen=True)
class VideoInfo:
    title: str
    seconds: int


class FetcherClient:
    """İş kuralı yok: yalnız yt-dlp'ye açılan kapı. Testte videos ile beslenir."""

    def __init__(self, videos: dict[str, VideoInfo] | None = None, broken: set[str] | None = None) -> None:
        self.videos = videos or {}
        self.broken = broken or set()

    async def probe(self, url: str) -> VideoInfo:
        if url not in self.videos:
            raise FetchError(url)
        return self.videos[url]

    async def download(self, url: str, fmt: str) -> bytes:
        if url in self.broken or url not in self.videos:
            raise FetchError(url)
        return f"{url}:{fmt}".encode()
