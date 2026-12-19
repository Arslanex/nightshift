"""
Sayfa standardı. Ofset yoktur. Sıra bir anahtar ve kimliktir.

PageRequest bağlam tipidir. Depo Page döner. İmleç opak dizgedir. Sorgu bu modülde yazılmaz.
"""

import base64
import json
from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


def clamp_limit(limit: int) -> int:
    """Birden küçük istek varsayılan limite, tavanın üstü tavana iner."""
    if limit < 1:
        return DEFAULT_LIMIT
    return min(limit, MAX_LIMIT)


@dataclass(frozen=True)
class PageRequest:
    """Liste girdisi. limit ve cursor adresin sorgusudur, *In gövdesine yazılmaz."""

    limit: int = DEFAULT_LIMIT
    cursor: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "limit", clamp_limit(self.limit))


@dataclass(frozen=True)
class Page(Generic[T]):
    """Liste çıktısı. Son sayfada next_cursor boştur."""

    items: list[T]
    next_cursor: str | None = None


def encode_cursor(key: str, row_id: str) -> str:
    """Sıra anahtarı ve kimliği opak imlece çevirir."""
    raw = json.dumps([key, row_id], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """İmleci sıra anahtarı ve kimlik olarak açar. Bozuksa ValueError."""
    pad = "=" * (-len(cursor) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + pad))
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValueError("imleç bozuk") from exc
    if not isinstance(data, list) or len(data) != 2 or not all(isinstance(x, str) for x in data):
        raise ValueError("imleç bozuk")
    return data[0], data[1]
