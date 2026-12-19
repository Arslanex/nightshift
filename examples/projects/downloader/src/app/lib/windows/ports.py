from datetime import datetime
from typing import Protocol


class ClockError(Exception):
    """Saat okunamadı; asıl çağrı çağırana çıkar."""


class LabelError(Exception):
    """Yardımcı etiket alınamadı; tur bozulmaz."""


class SinkError(Exception):
    """İlerleme bildirimi başarısız; karar değişmez."""


class Clock(Protocol):
    def now(self) -> datetime: ...


class LabelPort(Protocol):
    def caption(self, seconds: int) -> str: ...


class ProgressSink(Protocol):
    def tick(self, label: str) -> None: ...
