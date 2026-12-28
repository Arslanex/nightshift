from typing import ClassVar, Literal

Kind = Literal["invalid", "unauthorized", "forbidden", "not_found", "conflict", "throttled"]


class AppError(Exception):
    """Bütün iş hatalarının tabanı. `code` istemcinin dallandığı sabittir."""

    code: ClassVar[str] = "app_error"
    kind: ClassVar[Kind] = "invalid"
    message: ClassVar[str] = "İşlem yapılamadı."


class Unauthorized(AppError):
    code = "session_invalid"
    kind = "unauthorized"
    message = "Oturum yok veya süresi dolmuş."


class Forbidden(AppError):
    code = "forbidden"
    kind = "forbidden"
    message = "Bu işlem için yetkiniz yok."


class StaleRecord(AppError):
    code = "stale_record"
    kind = "conflict"
    message = "Kayıt bu sırada değişmiş. Yenileyip tekrar deneyin."
