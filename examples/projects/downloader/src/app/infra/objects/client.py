class ObjectsClient:
    """İş kuralı yok: yalnız nesne deposuna açılan kapı."""

    def __init__(self, bucket: str = "videos") -> None:
        self.bucket = bucket
        self.blobs: dict[str, bytes] = {}

    async def put(self, key: str, data: bytes) -> str:
        self.blobs[key] = data
        return key

    async def signed_url(self, key: str, seconds: int = 900) -> str:
        return f"https://objects.example/{self.bucket}/{key}?ttl={seconds}"
