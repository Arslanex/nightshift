from typing import ClassVar, Literal

Kind = Literal["invalid", "unauthorized", "not_found", "conflict"]


class AppError(Exception):
    """Bütün iş hatalarının tabanı. `code` istemcinin dallandığı sabittir."""

    code: ClassVar[str] = "app_error"
    kind: ClassVar[Kind] = "invalid"
    message: ClassVar[str] = "İşlem yapılamadı."


class InvalidValue(AppError):
    """Şemadan geçen ama veritabanının saklayamadığı değer."""

    code = "validation_error"
    message = "Gönderilen veri geçersiz."
