"""Süre penceresi: sınır ve saatle izin ver; yardımcı etiket bozulursa degraded (I/O yok)."""

from .engine import WindowEngine
from .ports import Clock, ClockError, LabelError, LabelPort, ProgressSink, SinkError
from .types import Degraded, Window, WindowRequest

__all__ = [
    "Clock",
    "ClockError",
    "Degraded",
    "LabelError",
    "LabelPort",
    "ProgressSink",
    "SinkError",
    "Window",
    "WindowEngine",
    "WindowRequest",
]
