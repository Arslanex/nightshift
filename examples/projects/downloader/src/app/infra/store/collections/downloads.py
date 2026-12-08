from dataclasses import dataclass


@dataclass
class Download:
    """downloads koleksiyonunun belgesi."""

    url: str
    title: str
    seconds: int
    format: str
    status: str = "queued"
    media_id: str | None = None
    error: str | None = None
    id: str = ""
    tenant: str = ""
