class StoreClient:
    """Belge veritabanı bağlantısı (burada bellek içi); iş kuralı yok."""

    def __init__(self) -> None:
        self.collections: dict[str, list] = {}

    def collection(self, name: str) -> list:
        return self.collections.setdefault(name, [])
