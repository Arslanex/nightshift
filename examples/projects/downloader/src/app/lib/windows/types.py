from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Degraded:
    step: str
    error: str


@dataclass(frozen=True)
class WindowRequest:
    seconds: int
    limit: int


@dataclass(frozen=True)
class Window:
    allowed: bool
    as_of: datetime
    degraded: list[Degraded] = field(default_factory=list)
