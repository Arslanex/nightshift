class AppError(Exception):
    """Bütün iş hatalarının tabanı. code istemciye döner; feature hataları bundan türer: raise XError(Code.y)."""

    def __init__(self, code: str):
        super().__init__(str(code))
        self.code = getattr(code, "value", code)
