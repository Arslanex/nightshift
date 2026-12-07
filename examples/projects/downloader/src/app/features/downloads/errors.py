from enum import Enum

from app.core.errors import AppError


class DownloadsErrorCode(str, Enum):
    not_found = "download_not_found"
    invalid_url = "invalid_url"
    too_long = "video_too_long"
    fetch_failed = "fetch_failed"
    already_finished = "already_finished"


class DownloadsError(AppError):
    pass
