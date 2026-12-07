class AppError(Exception):
    """Bütün iş hatalarının tabanı: code istemciye döner."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
