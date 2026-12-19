from app.lib.windows import WindowEngine

from .adapters import SystemClock


def make_windows() -> WindowEngine:
    return WindowEngine(SystemClock())
