from .client import StoreClient


class TenantRepo:
    """Her sorguya kiracı anahtarını zorlayan taban."""

    collection = ""

    def __init__(self, client: StoreClient, tenant: str = "default") -> None:
        self.client = client
        self.tenant = tenant

    def rows(self) -> list[dict]:
        return [r for r in self.client.collection(self.collection) if r["tenant"] == self.tenant]

    def put(self, row: dict) -> dict:
        row = {**row, "tenant": self.tenant}
        self.client.collection(self.collection).append(row)
        return row
