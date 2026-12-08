from dataclasses import dataclass


@dataclass
class Media:
    """media koleksiyonunun belgesi."""

    title: str
    key: str
    seconds: int
    id: str = ""
    created_at: int = 0
    tenant: str = ""
