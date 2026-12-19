from dataclasses import dataclass
from datetime import datetime


@dataclass
class Session:
    """sessions koleksiyonunun belgesi; ham jeton yazılmaz."""

    user_id: str
    token_hash: str
    expires_at: datetime
    id: str = ""
    tenant_id: str | None = None
