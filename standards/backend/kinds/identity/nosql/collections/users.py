from dataclasses import dataclass


@dataclass
class User:
    """users koleksiyonunun belgesi."""

    email: str
    password_hash: str
    id: str = ""
    tenant_id: str | None = None
