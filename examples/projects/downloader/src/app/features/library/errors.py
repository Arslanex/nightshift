from enum import Enum

from app.core.errors import AppError


class LibraryErrorCode(str, Enum):
    not_found = "media_not_found"


class LibraryError(AppError):
    pass
