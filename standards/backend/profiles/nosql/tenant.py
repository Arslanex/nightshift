class TenantRepo:
    """
    Her sorguya kiracı anahtarını zorlayan taban sınıf. Depo model alır, model döner (collections/).
    Sayfa core.pagination ile aynıdır: PageRequest alır, Page döner, ofset yok.
    """

    collection = ""

    def __init__(self, client, tenant: str | None = None) -> None:
        self.rows = client.collection(self.collection)
        self.tenant = tenant
