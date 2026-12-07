class StoreClient:
    """Belge veritabanı bağlantısı (burada bellek içi); iş kuralı yok."""

    def __init__(self) -> None:
        self.collections: dict[str, list[dict]] = {}

    def collection(self, name: str) -> list[dict]:
        return self.collections.setdefault(name, [])
