from enum import Enum

from app.core.errors import AppError


class IdentityErrorCode(str, Enum):
    email_taken = "email_taken"
    bad_credentials = "bad_credentials"
    no_session = "no_session"
    unauthenticated = "unauthenticated"


class IdentityError(AppError):
    """Kimlik iş hatası; kod STATUS tablosundan HTTP durumuna çevrilir."""
