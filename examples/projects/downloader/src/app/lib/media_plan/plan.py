import re

from .types import MediaPlan

_YOUTUBE = re.compile(r"^https://(www\.)?(youtube\.com/watch\?v=|youtu\.be/)[\w-]{6,}")
FORMATS = {"audio": "m4a", "720p": "mp4-720", "1080p": "mp4-1080"}


class PlanError(ValueError):
    """Plan kurulamadı: adres ya da kalite geçersiz."""


def make_plan(url: str, quality: str) -> MediaPlan:
    if not _YOUTUBE.match(url):
        raise PlanError("url")
    if quality not in FORMATS:
        raise PlanError("quality")
    return MediaPlan(url=url, format=FORMATS[quality])
