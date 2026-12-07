from dataclasses import dataclass


@dataclass
class DownloadIn:
    url: str
    quality: str = "720p"


@dataclass
class DownloadOut:
    id: str
    status: str
    title: str
    media_id: str | None = None
