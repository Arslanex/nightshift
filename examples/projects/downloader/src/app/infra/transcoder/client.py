class TranscoderClient:
    """İş kuralı yok: yalnız ffmpeg'e açılan kapı."""

    async def convert(self, data: bytes, fmt: str) -> bytes:
        return data + f"|{fmt}".encode()
