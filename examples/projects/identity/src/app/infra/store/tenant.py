class TenantRepo:
    """Her sorguya kiracı anahtarını zorlayan taban."""

    collection = ""

    def __init__(self, client, tenant: str = "t1") -> None:
        self.rows = client.collections.setdefault(self.collection, [])
        self.tenant = tenant
