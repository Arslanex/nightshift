from dataclasses import dataclass


@dataclass
class Session:
    """sessions koleksiyonunun belgesi."""

    user_id: str
    token: str = ""
