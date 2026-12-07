class StoreClient:
    """Veritabanı bağlantısı; iş kuralı yok."""

    def __init__(self) -> None:
        self.collections: dict[str, list[dict]] = {}
